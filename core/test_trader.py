from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

STREAM = str(uuid4())
TARGET = override_settings(V2_STREAM_ID=STREAM, V2_ACCOUNT_REF="fixture")
PAGE = "/bot/buy/"
SUBMIT = "/api/traders/submit/"


def status_url(operation):
    return f"/api/traders/requests/{operation}/"


def operator(email="owner@example.org", staff=True):
    return get_user_model().objects.create_user(
        email=email, name="Operator", password=None, is_staff=staff,
    )


@TARGET
class BuyViews(TestCase):
    def setUp(self):
        self.owner = operator()
        self.client.force_login(self.owner)

    @patch("core.trader.connections", {"default": None, "v2": object()})
    def test_use_configured_journal_without_fallback(self):
        from core import trader

        self.assertIs(trader._journal(), trader.connections["v2"])

    def test_release_wire_vector(self):
        # Checked against Request.canonical_body and encode_client_order_id at 0c8b59f.
        from core.trader import _payload

        payload, digest = _payload(
            "fixture", 3, "3be9b8e1-7411-4674-957d-ae897ed59152", "ETHUSDT", "10",
            datetime(2026, 12, 15, tzinfo=UTC), 42,
        )
        self.assertEqual(digest, "b0bf8eeb76289a64dce496c7a757f4038e8ff95196458ae0c9215688d2810ffe")
        self.assertEqual(payload["client_order_id"], "V2HPU3RYLUCFDHJFL5V2EX5VMRKI")
        self.assertEqual(payload["requested"]["expires_at"], "2026-12-15T00:01:00Z")
        self.assertIsNone(payload["accounting_summary"])

    def test_requires_operator_session_and_csrf(self):
        for client, code in [(Client(), 302), (Client(), 403)]:
            if code == 403:
                client.force_login(operator("reader@example.org", False))
            for method, path in [(client.get, PAGE), (client.post, SUBMIT),
                                 (client.get, status_url(uuid4()))]:
                self.assertEqual(method(path, HTTP_AUTHORIZATION="Bearer diagnostic").status_code, code)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(SUBMIT).status_code, 403)
        self.assertEqual(self.client.get(SUBMIT).status_code, 405)

    @patch("core.trader.lookup", return_value=None)
    def test_confirm_retry_and_refresh(self, lookup):
        form = self.client.get(PAGE)
        self.assertContains(form, "compra real")
        operation = form.context["request_id"]
        self.assertEqual(self.client.get(PAGE).context["request_id"], operation)
        data = dict(request_id=operation, symbol="ETHUSDT", quote_budget="10", confirm="yes")
        with patch("core.trader.publish") as publish:
            for bad in [dict(confirm=""), dict(symbol="ETHBTC"), dict(symbol=" USDT"),
                        dict(quote_budget="0"), dict(quote_budget="NaN"), dict(quote_budget="1e9"),
                        dict(quote_budget="-5"), dict(request_id=str(uuid4()))]:
                self.assertEqual(self.client.post(SUBMIT, {**data, **bad}).status_code, 400)
            publish.assert_not_called()
            publish.side_effect = DatabaseError("secret")
            error = self.client.post(SUBMIT, data)
            self.assertEqual(error.status_code, 503)
            self.assertNotIn(b"secret", error.content)
            self.assertEqual(self.client.get(PAGE).context["request_id"], operation)
            publish.side_effect = None
            publish.return_value = dict(status="PENDING", published=True, request_id=operation)
            response = self.client.post(SUBMIT, data)
            self.assertEqual(response.status_code, 202)
            self.assertEqual(response.json()["status"], "PENDING")
            lookup.return_value = publish.return_value
            self.assertContains(self.client.get(PAGE), "PENDING")
            self.assertNotContains(self.client.get(PAGE), "Enviar solicitud")
            self.assertEqual(self.client.get(status_url(operation)).json(), publish.return_value)

    @override_settings(V2_STREAM_ID="")
    def test_no_implicit_target(self):
        self.assertEqual(self.client.get(PAGE).status_code, 503)


@skipUnless(connection.vendor == "postgresql", "requires disposable PostgreSQL harness")
@TARGET
class BuyJournal(TransactionTestCase):
    """Only the columns used by the producer, in a fresh disposable test schema."""

    def setUp(self):
        self.assertTrue(connection.settings_dict["NAME"].startswith("test_django_passkey_"))
        with connection.cursor() as cur:
            cur.execute("CREATE SCHEMA v2")
            self.addCleanup(self.drop_fixture)
            cur.execute("""
                CREATE TABLE v2.streams(stream_id uuid primary key, account_ref text,
                    accounting_rules_version text, next_seq bigint);
                CREATE TABLE v2.messages(stream_id uuid, account_ref text, message_id uuid,
                    seq bigint, type text, contract_version text, accounting_rules_version text,
                    parent_message_id uuid, split_index int,
                    recorded_at timestamptz, operation_id uuid, revision int, payload jsonb,
                    body_hash text, trader_id text, submission_key text, client_order_id text,
                    UNIQUE(stream_id,seq), UNIQUE(stream_id,operation_id,revision));
                CREATE UNIQUE INDEX enqueue_key ON v2.messages(stream_id,trader_id,submission_key)
                    WHERE revision=1
            """)
            cur.execute("INSERT INTO v2.streams VALUES (%s,'fixture','0.0.2',5)", [STREAM])
            cur.execute("""
                INSERT INTO v2.messages(stream_id,seq,type,payload)
                VALUES (%s,1,'InitialState','{}'), (%s,2,'SellRequest','{"status":"SUCCESS"}'),
                       (%s,3,'Reconciliation','{"kind":"CORRECTION"}'),
                       (%s,4,'Reconciliation','{"kind":"BUY_CONTROL"}')
            """, [STREAM]*4)
        self.user = operator()
        self.client.force_login(self.user)
        self.op = self.client.get(PAGE).context["request_id"]
        self.data = dict(request_id=self.op, symbol="ETHUSDT", quote_budget="10", confirm="yes")

    def drop_fixture(self):
        with connection.cursor() as cur:
            cur.execute("DROP SCHEMA v2 CASCADE")

    def test_concurrent_retry_and_immutable_intent(self):
        barrier = Barrier(2)

        def submit():
            client = Client()
            client.cookies = self.client.cookies.copy()
            try:
                barrier.wait(timeout=5)
                return client.post(SUBMIT, self.data).json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: submit(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["status"], "PENDING")
        self.assertIsNone(results[0]["outcome"])
        self.assertEqual(self.client.post(SUBMIT, dict(self.data, quote_budget="11")).status_code, 409)
        with connection.cursor() as cur:
            cur.execute("SELECT next_seq FROM v2.streams")
            self.assertEqual(cur.fetchone(), (6,))
            cur.execute("""SELECT payload->'requested'->>'decision_watermark',
                payload->'requested'->'context'->>'observations', accounting_rules_version,
                length(client_order_id), length(body_hash) FROM v2.messages WHERE seq=5""")
            self.assertEqual(cur.fetchall(), [("2", "[]", "0.0.2", 28, 64)])

    def test_owner_status_and_outcome(self):
        response = self.client.post(SUBMIT, self.data, HTTP_ACCEPT="text/html")
        self.assertRedirects(response, PAGE)
        url = status_url(self.op)
        other = Client()
        other.force_login(operator("another@example.org"))
        self.assertEqual(other.get(url).status_code, 404)
        for revision, state in enumerate(["SUBMITTING", "UNKNOWN", "SUCCESS"], 2):
            with connection.cursor() as cur:
                cur.execute("""
                    INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,
                        operation_id,revision,trader_id,submission_key,client_order_id,payload)
                    SELECT stream_id,account_ref,%s,seq+%s,type,operation_id,%s,trader_id,
                        submission_key,client_order_id,payload || %s::jsonb
                    FROM v2.messages WHERE seq=5
                """, [str(uuid4()), revision, revision, {
                    "SUBMITTING": '{"status":"SUBMITTING"}',
                    "UNKNOWN": '{"status":"UNKNOWN","observed_execution":{"order_id":"42"}}',
                    "SUCCESS": '{"status":"SUCCESS","outcome":{"order_id":"42"},"accounting_summary":{"child_count":2}}',
                }[state]])
                if state == "SUCCESS":
                    cur.execute("""
                        INSERT INTO v2.messages(stream_id,seq,type,parent_message_id,split_index,payload)
                        SELECT stream_id,10,'LotMovement',message_id,0,
                            '{"reason":"CASH","asset":"USDT","quantity_delta":"-10"}'::jsonb
                        FROM v2.messages WHERE revision=4
                    """)
            current = self.client.get(url).json()
            self.assertEqual(current["status"], state)
            self.assertContains(self.client.get(PAGE), state)
            if state == "UNKNOWN":
                self.assertEqual(current["order_id"], "42")
                self.assertIsNone(current["outcome"])
        self.assertEqual(current["movements"][0]["delta"], "-10")
        self.assertEqual(current["accounting_summary"]["child_count"], 2)
        self.assertEqual(self.client.post(SUBMIT, self.data).json(), current)

    def test_rollback_and_fail(self):
        with connection.cursor() as cur:
            cur.execute("ALTER TABLE v2.streams ADD CONSTRAINT refuse CHECK(next_seq=5)")
            self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 503)
            self.assertEqual(self.client.get(status_url(self.op)).status_code, 404)
            cur.execute("ALTER TABLE v2.streams DROP CONSTRAINT refuse")
            self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 202)
            new = dict(request_id=self.op, new="yes")
            self.assertEqual(self.client.post(SUBMIT, new).status_code, 409)
            cur.execute("""
                INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,
                    operation_id,revision,trader_id,submission_key,client_order_id,payload)
                SELECT stream_id,account_ref,%s,6,type,operation_id,2,trader_id,
                    submission_key,client_order_id,payload ||
                    '{"status":"FAIL","error_code":"BUY_PAUSED"}'::jsonb
                FROM v2.messages WHERE seq=5
            """, [str(uuid4())])
        self.assertContains(self.client.get(PAGE), "BUY_PAUSED")
        self.assertRedirects(self.client.post(SUBMIT, new), PAGE)
        self.assertNotEqual(self.client.get(PAGE).context["request_id"], self.op)
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 400)
