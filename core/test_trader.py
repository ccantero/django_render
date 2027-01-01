import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import DatabaseError, OperationalError, connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from core.models import BotControl

STREAM = str(uuid4())
TARGET = override_settings(V2_STREAM_ID=STREAM, V2_ACCOUNT_REF="fixture")
PAGE = "/bot/buy/"
SUBMIT = "/api/traders/submit/"
AGENT_TOKEN = "trader_v1_" + "a" * 43
OTHER_TOKEN = "trader_v1_" + "b" * 43
ROTATED_TOKEN = "trader_v1_" + "c" * 43
DIAGNOSTICS_TOKEN = "diagnostics-fixture"
BUY = {"operation": "BUY", "symbol": "ETHUSDT", "quote_budget": "10"}
SELL = {"operation": "SELL", "symbol": "ETHUSDT", "base_quantity": "0.1"}


def agent_tokens(*, stream=STREAM, account="fixture", **traders):
    digests = {name: [hashlib.sha256(token.encode()).hexdigest() for token in tokens]
               for name, tokens in traders.items()}
    return json.dumps(dict(stream_id=stream, account_ref=account, traders=digests))


AGENTS = override_settings(
    TRADER_API_TOKEN_DIGESTS=agent_tokens(alpha=[AGENT_TOKEN, ROTATED_TOKEN], beta=[OTHER_TOKEN]),
    BOT_DIAGNOSTICS_API_TOKEN=DIAGNOSTICS_TOKEN,
)


def agent_post(data=BUY, key="fixture-intent", token=AGENT_TOKEN, client=None):
    headers = {"Idempotency-Key": key}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    client = client or Client(enforce_csrf_checks=True)
    return client.post(SUBMIT, data, content_type="application/json", headers=headers)


def agent_get(operation, token=AGENT_TOKEN):
    return Client().get(status_url(operation), headers={"Authorization": f"Bearer {token}"})


class SilentPostgres:
    """Forward a disposable PostgreSQL session, suppress replies after one SQL command."""

    def __init__(self, port, command):
        import socket
        from threading import Event, Thread

        self.command = command
        self.port = int(port)
        self.server = socket.create_server(('127.0.0.1', 0))
        self.server.settimeout(10)
        self.address = self.server.getsockname()
        self.hit, self.done = Event(), Event()
        self.thread = Thread(target=self.forward, daemon=True)

    def forward(self):
        import socket
        from select import select

        with self.server.accept()[0] as client, socket.create_connection(('127.0.0.1', self.port)) as db:
            while not self.done.is_set():
                ready, _, _ = select([client, db], [], [], .1)
                for src in ready:
                    chunk = src.recv(65536)
                    if not chunk:
                        return
                    if src is client:
                        db.sendall(chunk)
                        if self.command in chunk:
                            db.recv(65536)  # Server completed the statement. Suppress its reply.
                            self.hit.set()
                            # Even if the server closes its end, keep the client TCP peer silent.
                            self.done.wait(20)
                            return
                    else:
                        client.sendall(chunk)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.done.set()
        self.thread.join(3)
        self.server.close()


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

    def test_agent_wire_vectors(self):
        from core import trader, trader_agent

        # Verified with BinanceBot Request.from_dict and canonical_body at acdc7ad.
        operation = "3be9b8e1-7411-4674-957d-ae897ed59152"
        for data, expected in [
            (BUY, "0437f69a33e876bdde9d33b1fd12c4c325f0719fc8a5e92e517ddfcb1eb37de2"),
            (SELL, "9ad967df35be2c451cff86698f85b7178ad13b9f470033d41850c68e797e94ee"),
        ]:
            with self.subTest(side=data["operation"]):
                intention = trader_agent.intention(json.dumps(data).encode())
                payload, digest = trader._agent_payload(
                    "fixture", "agent:alpha", operation, "agent:" + operation,
                    intention, datetime(2026, 12, 22, tzinfo=UTC), 42,
                )
                self.assertEqual(digest, expected)
                self.assertEqual(payload["client_order_id"], "V2HPU3RYLUCFDHJFL5V2EX5VMRKI")

    def test_requires_operator_session_and_csrf(self):
        for client, code in [(Client(), 302), (Client(), 403)]:
            if code == 403:
                client.force_login(operator("reader@example.org", False))
            self.assertEqual(client.get(PAGE, HTTP_AUTHORIZATION="Bearer diagnostic").status_code, code)
            self.assertEqual(client.post(SUBMIT).status_code, code)
            self.assertEqual(client.get(status_url(uuid4())).status_code, code)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(SUBMIT).status_code, 403)
        self.assertEqual(self.client.get(SUBMIT).status_code, 405)

    @AGENTS
    @patch("core.trader.current", return_value=None)
    def test_authorization_header_selects_api_even_with_valid_staff_session(self, current):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        operation = client.get(PAGE).context["request_id"]
        form = dict(request_id=operation, symbol="ETHUSDT", quote_budget="10", confirm="yes")
        csrf = {"X-CSRFToken": client.cookies["csrftoken"].value}
        with patch("core.trader.publish", return_value={"status": "PENDING"}) as publish:
            for authorization in ("", "Bearer", "Bearer wrong", "Basic invalid", f"Bearer {DIAGNOSTICS_TOKEN}"):
                for method, path in [(client.post, SUBMIT), (client.get, SUBMIT),
                                     (client.get, status_url(operation)), (client.post, status_url(operation))]:
                    with self.subTest(authorization=authorization, method=method.__name__, path=path):
                        response = method(path, form, headers={**csrf, "Authorization": authorization})
                        self.assertEqual(response.status_code, 401)
                        self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
            self.assertEqual(client.post(SUBMIT, form, HTTP_AUTHORIZATION="Bearer wrong").status_code, 401)
            self.assertEqual(client.post(status_url(operation), HTTP_AUTHORIZATION="Bearer wrong").status_code, 401)
            headers = {"Authorization": f"Bearer {AGENT_TOKEN}"}
            self.assertEqual(client.post(SUBMIT, form, headers=headers).status_code, 415)
            self.assertEqual(client.get(SUBMIT, headers=headers).status_code, 405)
            self.assertEqual(client.post(status_url(operation), headers=headers).status_code, 405)
            self.assertEqual(client.post(SUBMIT, form).status_code, 403)
            self.assertEqual(client.post(status_url(operation)).status_code, 403)
            publish.assert_not_called()
            self.assertEqual(client.post(SUBMIT, form, headers=csrf).status_code, 202)
            publish.assert_called_once_with(self.owner.pk, operation, "ETHUSDT", "10")

    @AGENTS
    def test_agent_authentication_and_privilege_boundaries(self):
        for token in (None, "unrecognized", DIAGNOSTICS_TOKEN):
            response = agent_post(token=token, client=self.client)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.headers["WWW-Authenticate"], "Bearer")
        self.assertEqual(agent_get(uuid4(), DIAGNOSTICS_TOKEN).status_code, 401)
        self.assertEqual(Client().get(status_url(uuid4()), HTTP_ACCEPT="application/json").status_code, 401)
        anon = Client(enforce_csrf_checks=True, headers={"Authorization": f"Bearer {AGENT_TOKEN}"})
        self.assertEqual(anon.get("/api/bot/health").status_code, 401)
        for path in (PAGE, "/bot/internal-buy/", "/bot/stop/", "/bot/resume/",
                     "/admin/", "/dashboard/dust/corrections/new/"):
            self.assertIn(anon.get(path).status_code, (302, 403))
            self.assertIn(anon.post(path, {"action": "ON", "confirm": "yes"}).status_code, (302, 403))
        self.assertFalse(BotControl.objects.exists())

    @AGENTS
    def test_agent_rejects_forged_identity_and_scope(self):
        for body in (dict(BUY, trader_id="beta"), dict(BUY, account_ref="other"),
                     dict(SELL, inventory_scope="HOLD"), dict(SELL, intent="PROTECTIVE_EXIT"),
                     dict(SELL, protective_trigger={}), dict(BUY, quote_budget=10),
                     dict(SELL, base_quantity="NaN"), dict(BUY, context={"clock": "yesterday"}),
                     dict(BUY, reason="\x00")):
            self.assertEqual(agent_post(body).status_code, 400)
        self.assertEqual(agent_post(key="").status_code, 400)
        self.assertEqual(agent_post(key="a" * 129).status_code, 400)
        self.assertEqual(agent_post('{"operation":"BUY","operation":"SELL"}').status_code, 400)
        self.assertEqual(agent_post(" " * 65537).status_code, 413)

    @AGENTS
    def test_agent_credentials_fail_closed(self):
        collision = agent_tokens(alpha=[AGENT_TOKEN], beta=[AGENT_TOKEN])
        for config in ("", "{", collision, agent_tokens(alpha=[DIAGNOSTICS_TOKEN])):
            with override_settings(TRADER_API_TOKEN_DIGESTS=config):
                self.assertEqual(agent_post().status_code, 401)
        with override_settings(BOT_DIAGNOSTICS_API_TOKEN=AGENT_TOKEN):
            self.assertEqual(agent_post().status_code, 401)

    @patch("core.trader.current", return_value=None)
    def test_confirm_retry_and_refresh(self, current):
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
            current.return_value = publish.return_value
            self.assertContains(self.client.get(PAGE), "PENDING")
            self.assertNotContains(self.client.get(PAGE), "Enviar solicitud")
            with patch("core.trader.lookup", return_value=publish.return_value):
                self.assertEqual(self.client.get(status_url(operation)).json(), publish.return_value)

    @patch("core.trader.current")
    def test_login_shows_prior_result_and_requires_explicit_successor(self, current):
        operation = str(uuid4())
        current.return_value = dict(status="UNKNOWN", request_id=operation)
        self.assertContains(self.client.get(PAGE), "Resultado incierto")
        new = dict(request_id=operation, new="yes")
        self.assertEqual(self.client.post(SUBMIT, new).status_code, 409)
        current.return_value["status"] = "SUCCESS"
        self.client.logout()
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(PAGE), "Compra ejecutada")
        self.assertRedirects(self.client.post(SUBMIT, new), PAGE)
        self.assertContains(self.client.get(PAGE), "Enviar solicitud")

    @patch("core.trader.current", return_value=None)
    def test_run_is_not_health_and_missing_evidence_is_safe(self, current):
        BotControl.objects.create(pk=1, is_paused=False)
        page = self.client.get(PAGE, {"symbol": "ETHUSDT"})
        self.assertContains(page, "Global · <strong>RUN</strong>")
        self.assertContains(page, "Salud del Worker · sin verificar")
        self.assertContains(page, "Saldo V2 no disponible")
        self.assertNotContains(page, "journal_usdt")
        self.assertContains(page, "Enviar solicitud")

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
                    accounting_state_hash text,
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

    def test_recent_successes_are_limited_and_isolated_from_other_accounts(self):
        from core import trader
        from core.trader_activity import recent_activity

        payload = {
            "status": "SUCCESS", "requested": {"symbol": "ETHUSDT", "reason": "take_profit_reached"},
            "outcome": {"executed_quote_quantity": "10.5", "executed_at_end": "2026-12-31T12:00:00Z",
                        "execution_kind": "PARTIAL"},
            "accounting_summary": {"allocated_cost_usdt": "10", "realized_pnl_usdt": "0.5",
                                   "cost_status": "KNOWN", "fee_cost_status": "KNOWN"},
        }
        with connection.cursor() as cur:
            for seq in range(10, 22):
                cur.execute("""
                    INSERT INTO v2.messages(stream_id,account_ref,seq,type,trader_id,operation_id,revision,payload)
                    VALUES (%s,%s,%s,'SellRequest',%s,%s,3,%s::jsonb)
                """, [STREAM, "fixture", seq, f"trader-{seq}", str(uuid4()), json.dumps(payload)])
            for stream, account, seq, status in [
                (STREAM, "other", 22, "SUCCESS"), (str(uuid4()), "fixture", 23, "SUCCESS"),
                (STREAM, "fixture", 24, "PENDING"), (STREAM, "fixture", 25, "FAIL"),
            ]:
                cur.execute("""
                    INSERT INTO v2.messages(stream_id,account_ref,seq,type,trader_id,operation_id,revision,payload)
                    VALUES (%s,%s,%s,'SellRequest','not-visible',%s,3,%s::jsonb)
                """, [stream, account, seq, str(uuid4()), json.dumps(payload | {"status": status})])
        rows, partial = trader.recent_operations()
        self.assertFalse(partial)
        history = recent_activity(rows)
        self.assertEqual([row["source"] for row in history], [f"trader-{seq}" for seq in range(21, 11, -1)])
        self.assertEqual(history[0]["percent"], "+5,00")
        self.assertEqual(history[0]["execution_kind"], "PARTIAL")

    def drop_fixture(self):
        with connection.cursor() as cur:
            cur.execute("DROP SCHEMA v2 CASCADE")

    def login_again(self):
        client = Client()
        client.force_login(self.user)
        return client

    def test_silent_postgres_releases_stream_and_recovers_commit(self):
        from threading import Event
        from time import monotonic
        from django_render.settings import journal_options
        from core import trader

        class JournalConnections(dict):
            def __getitem__(self, alias):
                return connections['default']  # Each journal thread has its own disposable connection.

        def publish():
            db = connections['default']
            options = journal_options(dict(db.settings_dict['OPTIONS'], sslmode='disable'))
            db.settings_dict = dict(db.settings_dict, HOST='127.0.0.1', PORT=proxy.address[1], OPTIONS=options)
            db.close()
            try:
                return trader.publish(self.user.pk, self.op, 'ETHUSDT', '10')
            finally:
                returned.set()

        for command in (b'FOR UPDATE', b'COMMIT'):
            returned = Event()
            with SilentPostgres(connection.settings_dict['PORT'], command) as proxy, \
                    patch.object(trader, 'connections', JournalConnections(v2=True)), \
                    patch.object(trader, '_JOURNAL_SECONDS', 6), ThreadPoolExecutor(1) as pool:
                failed = pool.submit(trader.bounded, publish)
                self.assertTrue(proxy.hit.wait(3))
                start = monotonic()
                with connection.cursor() as cur:
                    # A separate backend must acquire the exact stream while the peer is still silent.
                    from django.db import transaction
                    with transaction.atomic():
                        cur.execute("SET LOCAL lock_timeout = '5500ms'")
                        cur.execute("SELECT next_seq FROM v2.streams WHERE stream_id=%s FOR UPDATE", [STREAM])
                        self.assertEqual(cur.fetchone()[0], 5 if command == b'FOR UPDATE' else 6)
                if command == b'FOR UPDATE':
                    self.assertGreater(monotonic() - start, 3)
                with self.assertRaises(DatabaseError):
                    failed.result(timeout=8)
                self.assertTrue(returned.wait(6))  # Allow a bounded Django autocommit reset.
            if command == b'FOR UPDATE':
                self.assertIsNone(trader.current(self.user.pk))
        self.assertEqual(trader.current(self.user.pk)['seq'], 5)
        self.assertEqual(trader.publish(self.user.pk, self.op, 'ETHUSDT', '10')['seq'], 5)
        with connection.cursor() as cur:
            cur.execute('SELECT count(*) FROM v2.messages WHERE revision=1')
            self.assertEqual(cur.fetchone()[0], 1)

    def test_concurrent_off_wins_over_displayed_on(self):
        from core.models import AppSetting

        url = '/bot/internal-buy/'
        clients = [self.client, self.login_again()]
        for _ in range(2):  # First missing, then already provisioned.
            form = dict(action='ON', confirm='yes', on_token=self.client.get(url).context['on_token'])
            barrier = Barrier(2)

            def write(index):
                try:
                    barrier.wait(timeout=4)
                    return clients[index].post(url, form if index else {'action': 'OFF'}).status_code
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(2) as pool:
                off, on = pool.map(write, (0, 1))
            self.assertEqual(off, 302)
            self.assertIn(on, (302, 409))
            self.assertTrue(AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value.startswith('OFF:'))
            self.assertEqual(self.client.post(url, form).status_code, 409)

    def test_current_ack_superseded_by_new_publication(self):
        import json
        from django.utils import timezone
        from core.models import AppSetting

        url = '/bot/internal-buy/'
        control = BotControl.objects.create(pk=1, is_paused=True)
        self.client.post(url, {'action': 'OFF', 'symbol': 'ETHUSDT'})
        value = AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value
        self.assertNotContains(self.client.get(url), 'Aplicado · OFF')
        now = timezone.now()
        with connection.cursor() as cur:
            cur.execute("""
                INSERT INTO v2.messages (stream_id,account_ref,seq,type,payload,recorded_at)
                VALUES (%s,'fixture',5,'Reconciliation',%s,%s)
            """, [STREAM, json.dumps(receipt_data(value, control, now)), now])
            cur.execute('UPDATE v2.streams SET next_seq=6')
        page = self.client.get(url)
        self.assertContains(page, 'Aplicado · OFF')
        self.assertContains(page, 'BUY pendientes · 0')
        self.assertContains(page, 'sin dato vigente')
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 202)
        self.assertNotContains(self.client.get(url), 'Aplicado · OFF')
        self.assertEqual(self.client.post(SUBMIT, self.data).json()['status'], 'PENDING')

    def test_lost_response_and_session_recover_current_intent(self):
        self.client.post(SUBMIT, self.data)  # discard response
        fresh = self.login_again()
        page = fresh.get(PAGE)
        self.assertEqual(page.context["request_id"], self.op)
        self.assertContains(page, "PENDING")
        self.assertNotContains(page, "Enviar solicitud")
        self.assertEqual(fresh.post(SUBMIT, self.data).json()["request_id"], self.op)
        self.assertEqual(fresh.post(SUBMIT, dict(request_id=self.op, new="yes")).status_code, 409)
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM v2.messages WHERE revision=1")
            self.assertEqual(cur.fetchone(), (1,))

    def test_concurrent_retry_and_immutable_intent(self):
        barrier = Barrier(2)

        clients = [self.client, self.login_again()]
        forms = [(client, client.get(PAGE).context["request_id"]) for client in clients]

        def submit(form):
            client, operation = form
            try:
                barrier.wait(timeout=5)
                return client.post(SUBMIT, dict(self.data, request_id=operation)).json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, forms))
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

    @AGENTS
    def test_agent_concurrent_retry_rotation_and_isolation(self):
        barrier = Barrier(2)

        def submit(token):
            try:
                barrier.wait(timeout=5)
                response = agent_post(token=token)
                return response.status_code, response.json(), list(response.cookies)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(submit, (AGENT_TOKEN, ROTATED_TOKEN))
        self.assertEqual(first, second)
        code, result, cookies = first
        self.assertEqual(code, 202)
        self.assertEqual(cookies, [])
        operation = result["operation_id"]
        self.assertEqual(result["trader_id"], "agent:alpha")
        self.assertEqual(result["requested"]["quote_budget"], "10")
        self.assertEqual(result["requested"]["context"]["observations"], [])
        self.assertEqual(agent_get(operation).json(), result)
        self.assertEqual(agent_get(operation, OTHER_TOKEN).status_code, 404)
        self.assertEqual(self.client.get(status_url(operation)).status_code, 404)
        self.assertEqual(agent_post(dict(BUY, quote_budget="11")).json()["error"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(agent_post(SELL).status_code, 409)
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM v2.messages WHERE revision=1")
            self.assertEqual(cur.fetchone(), (1,))
        with override_settings(TRADER_API_TOKEN_DIGESTS=agent_tokens(alpha=[ROTATED_TOKEN], beta=[OTHER_TOKEN])):
            self.assertEqual(agent_get(operation).status_code, 401)
            self.assertEqual(agent_post(token=ROTATED_TOKEN).json(), result)
        other = agent_post(SELL, token=OTHER_TOKEN).json()
        self.assertNotEqual(other["operation_id"], operation)
        self.assertEqual(other["requested"]["inventory_scope"], "TRADING")
        self.assertEqual(other["requested"]["intent"], "DISCRETIONARY")
        self.assertEqual(other["requested"]["planned_to_sell"], "0.1")
        with override_settings(V2_ACCOUNT_REF="other-account"):
            self.assertEqual(agent_get(operation).status_code, 401)
            self.assertEqual(agent_post().status_code, 401)
        other_stream = str(uuid4())
        with connection.cursor() as cur:
            cur.execute("INSERT INTO v2.streams VALUES (%s,'fixture','0.0.2',2)", [other_stream])
            cur.execute("INSERT INTO v2.messages(stream_id,seq,type,payload) VALUES (%s,1,'InitialState','{}')",
                        [other_stream])
        with override_settings(V2_STREAM_ID=other_stream):
            self.assertEqual(agent_post().status_code, 401)
            with override_settings(TRADER_API_TOKEN_DIGESTS=agent_tokens(stream=other_stream, alpha=[ROTATED_TOKEN])):
                new_stream = agent_post(token=ROTATED_TOKEN).json()
                self.assertNotEqual(new_stream["operation_id"], operation)
                self.assertEqual(new_stream["stream_id"], other_stream)
                self.assertEqual(agent_get(operation, ROTATED_TOKEN).status_code, 404)

    @AGENTS
    def test_agent_concurrent_distinct_intentions_publish_independently(self):
        intentions = [(BUY, "buy-intent", AGENT_TOKEN), (SELL, "sell-intent", AGENT_TOKEN)]
        responses = [(response.status_code, response.json())
                     for response in self._concurrent_agent_posts(intentions)]
        self.assertEqual([code for code, _ in responses], [202, 202])
        buy, sell = [result for _, result in responses]
        self.assertNotEqual(buy["operation_id"], sell["operation_id"])
        self.assertEqual({buy["seq"], sell["seq"]}, {5, 6})
        for (body, key, token), (_, result) in zip(intentions, responses):
            self.assertEqual(result["status"], "PENDING")
            self.assertEqual(result["trader_id"], "agent:alpha")
            self.assertEqual(result["requested"]["operation"], body["operation"])
            self.assertEqual(agent_post(body, key=key, token=token).json(), result)
        with connection.cursor() as cur:
            cur.execute("SELECT next_seq FROM v2.streams WHERE stream_id=%s", [STREAM])
            self.assertEqual(cur.fetchone(), (7,))

    def _concurrent_agent_posts(self, intentions):
        barrier = Barrier(len(intentions))

        def synchronize_at_stream_lock(execute, sql, params, many, context):
            if "FROM v2.streams" in sql and "FOR UPDATE" in sql:
                barrier.wait(timeout=5)
            return execute(sql, params, many, context)

        def submit(intention):
            try:
                with connection.execute_wrapper(synchronize_at_stream_lock):
                    return agent_post(*intention)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(len(intentions)) as pool:
            return list(pool.map(submit, intentions))

    def _journal_size(self):
        with connection.cursor() as cur:
            cur.execute("""
                SELECT next_seq, (SELECT count(*) FROM v2.messages WHERE stream_id=%s)
                FROM v2.streams WHERE stream_id=%s
            """, [STREAM, STREAM])
            return cur.fetchone()

    @AGENTS
    def test_agent_stream_rate_is_shared_and_replay_bypasses_it(self):
        earlier = []
        for index in range(7):
            token = AGENT_TOKEN if index % 2 else OTHER_TOKEN
            response = agent_post(key=f"earlier-{index}", token=token)
            self.assertEqual(response.status_code, 202)
            earlier.append(response.json())

        candidates = [(BUY, "competing-buy", AGENT_TOKEN), (SELL, "competing-sell", OTHER_TOKEN)]
        responses = self._concurrent_agent_posts(candidates)
        self.assertEqual(sorted(response.status_code for response in responses), [202, 429])
        rejected = next(index for index, response in enumerate(responses) if response.status_code == 429)
        self.assertEqual(responses[rejected].json(), {"error": "publication_backpressure", "reason": "rate_limit"})
        self.assertIn(int(responses[rejected].headers["Retry-After"]), range(1, 61))
        size = (13, 12)  # Four fixture rows plus eight accepted publications.
        self.assertEqual(self._journal_size(), size)

        self.assertEqual(agent_post(*candidates[rejected]).status_code, 429)
        self.assertEqual(agent_post(key="earlier-0", token=OTHER_TOKEN).json(), earlier[0])
        self.assertEqual(agent_get(earlier[0]["operation_id"], OTHER_TOKEN).json(), earlier[0])
        conflict = agent_post(SELL, key="earlier-0", token=OTHER_TOKEN)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["error"], "IDEMPOTENCY_CONFLICT")
        self.assertEqual(self._journal_size(), size)

        # Human BUYs use their existing flow even when external publications are limited.
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 202)
        self.assertEqual(self._journal_size(), (14, 13))
        with connection.cursor() as cur:
            cur.execute("UPDATE v2.messages SET recorded_at=statement_timestamp()-interval '61 seconds' "
                        "WHERE operation_id=%s AND revision=1", [earlier[0]["operation_id"]])
        self.assertEqual(agent_post(*candidates[rejected]).status_code, 202)
        self.assertEqual(self._journal_size(), (15, 14))

    @AGENTS
    def test_agent_outstanding_ceiling_releases_only_after_terminal_revision(self):
        def age_publications():
            with connection.cursor() as cur:
                cur.execute("""
                    UPDATE v2.messages
                    SET recorded_at=statement_timestamp()-interval '2 minutes',
                        payload=jsonb_set(payload, '{requested,expires_at}',
                            '"2000-01-01T00:00:00Z"'::jsonb)
                    WHERE revision=1 AND trader_id LIKE 'agent:%'
                """)

        earlier = []
        for index in range(15):
            if index == 8:
                age_publications()
            response = agent_post(key=f"unresolved-{index}")
            self.assertEqual(response.status_code, 202)
            earlier.append(response.json()["operation_id"])
        age_publications()
        self._agent_revision(earlier[0], 2, {"status": "SUBMITTING"})
        self._agent_revision(earlier[0], 3, {"status": "UNKNOWN", "error_code": "EXTERNAL_OUTCOME_UNKNOWN"})

        candidates = [(SELL, "first-sell", AGENT_TOKEN), (SELL, "second-sell", OTHER_TOKEN)]
        responses = self._concurrent_agent_posts(candidates)
        self.assertEqual(sorted(response.status_code for response in responses), [202, 429])
        rejected = next(index for index, response in enumerate(responses) if response.status_code == 429)
        self.assertEqual(responses[rejected].json(),
                         {"error": "publication_backpressure", "reason": "outstanding_limit"})
        self.assertEqual(responses[rejected].headers["Retry-After"], "15")
        size = (23, 22)  # Four fixture rows, sixteen publications, and two revisions.
        self.assertEqual(self._journal_size(), size)
        self.assertEqual(agent_post(*candidates[rejected]).status_code, 429)
        self.assertEqual(agent_post(key="unresolved-0").json()["status"], "UNKNOWN")
        self.assertEqual(self._journal_size(), size)
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 202)

        self._agent_revision(earlier[0], 4, {"status": "FAIL", "error_code": "EXCHANGE_ZERO_EXECUTION"})
        self.assertEqual(agent_post(*candidates[rejected]).status_code, 202)
        self.assertEqual(self._journal_size(), (26, 25))
        self.assertEqual(agent_post(SELL, key="third-sell").status_code, 429)

    @AGENTS
    def test_agent_can_publish_sell_while_buy_is_pending_or_unknown(self):
        response = agent_post(BUY, key="buy-intent")
        self.assertEqual(response.status_code, 202)
        buy = response.json()["operation_id"]
        for state, quantity in [("PENDING", "0.1"), ("UNKNOWN", "0.2")]:
            with self.subTest(state=state):
                if state == "UNKNOWN":
                    self._agent_revision(buy, 2, {"status": "SUBMITTING"})
                    self._agent_revision(buy, 3, {"status": "UNKNOWN", "error_code": "EXTERNAL_OUTCOME_UNKNOWN"})
                self.assertEqual(agent_get(buy).json()["status"], state)
                response = agent_post(dict(SELL, base_quantity=quantity), key=f"sell-during-{state}")
                self.assertEqual(response.status_code, 202)
                sell = response.json()
                self.assertNotEqual(sell["operation_id"], buy)
                self.assertEqual(sell["status"], "PENDING")
                self.assertEqual(sell["requested"]["planned_to_sell"], quantity)
                self.assertEqual(agent_get(buy).json()["status"], state)

    @AGENTS
    def test_agent_survives_a_committed_response_loss(self):
        from core import trader

        bounded = trader.bounded

        def lose_response(call, *args):
            bounded(call, *args)
            raise OperationalError("simulated HTTP response loss after commit")

        with patch.object(trader, "bounded", side_effect=lose_response):
            self.assertEqual(agent_post(SELL).status_code, 503)
        recovered = agent_post(SELL).json()
        self.assertEqual(recovered["status"], "PENDING")
        self.assertEqual(agent_get(recovered["operation_id"]).json(), recovered)
        with connection.cursor() as cur:
            cur.execute("SELECT type, seq, revision FROM v2.messages WHERE revision=1")
            self.assertEqual(cur.fetchall(), [("SellRequest", recovered["publication"]["seq"], 1)])

    @AGENTS
    def test_agent_context_is_preserved_and_status_comes_from_journal(self):
        clock = datetime.now(UTC).isoformat()
        context = dict(clock=clock, economic_watermark=2, policy_version="fixture-v1",
                       versions=dict(config="fixed", model=None, prompt=None),
                       observations=[dict(observed_at=clock, price="100")],
                       missing_inputs=["positions"], finding_ids=[], positions=[])
        data = dict(SELL, context=context, reason="Test decision")
        creation = agent_post(data)
        self.assertEqual(creation.status_code, 202)
        first = creation.json()
        operation = first["operation_id"]
        self.assertEqual(creation.headers["Location"], status_url(operation))
        self.assertEqual(first["requested"]["context"], context)
        self.assertEqual(first["requested"]["decision_watermark"], 2)
        self.assertEqual(agent_post(dict(data, context=dict(context, policy_version="changed"))).status_code, 409)
        self.assertEqual(agent_post(SELL).status_code, 409)
        self.assertEqual(agent_post(dict(data, symbol="ethusdt", base_quantity="0.100")).json(), first)

        observed = dict(order_id="42", exchange_status="PARTIALLY_FILLED", executed_base_quantity="0.05",
                        executed_quote_quantity="5", fees=[], fills=[dict(trade_id=19, base_quantity="0.05")])
        fee = dict(asset="USDT", quantity="0.01")
        outcome = dict(observed, exchange_status="EXPIRED", execution_kind="PARTIAL", fees=[fee])
        summary = dict(child_count=2, net_asset_deltas={"ETH": "-0.05", "USDT": "4.99"})
        cases = [
            dict(status="PENDING", admission={"wait_reason": "DEPENDENT_EXECUTION_UNRESOLVED"}),
            dict(status="SUBMITTING"),
            dict(status="UNKNOWN", error_code="EXTERNAL_OUTCOME_UNKNOWN", observed_execution=observed),
            dict(status="SUCCESS", outcome=outcome, accounting_summary=summary),
        ]
        for revision, update in enumerate(cases, 2):
            self._agent_revision(operation, revision, update)
            current = agent_get(operation).json()
            self.assertEqual(current["status"], update["status"])
            self.assertEqual(current["revision"], revision)
            self.assertEqual(current["publication"], first["publication"])
            self.assertEqual(current["requested"], first["requested"])
            replay = agent_post(data)
            if update["status"] != "SUCCESS":
                self.assertEqual(replay.status_code, 202)
                self.assertIsNone(current["outcome"])
                self.assertIsNone(current["accounting_summary"])
                self.assertEqual(current["movements"], [])
            self.assertEqual(replay.json(), current)
            if update["status"] == "PENDING":
                self.assertEqual(current["wait_reason"], "DEPENDENT_EXECUTION_UNRESOLVED")
            if update["status"] == "UNKNOWN":
                self.assertEqual(current["order_id"], "42")
                self.assertEqual(current["observed_execution"], observed)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(current["outcome"]["fees"], [fee])
        self.assertEqual(current["outcome"]["execution_kind"], "PARTIAL")
        self.assertEqual(current["accounting_summary"], summary)
        self.assertEqual([movement["delta"] for movement in current["movements"]], ["-0.05", "4.99"])
        self.assertEqual([movement["split_index"] for movement in current["movements"]], [0, 1])

        next_request = agent_post(key="after-success").json()
        self._agent_revision(next_request["operation_id"], 2, dict(
            status="FAIL", error_code="INSUFFICIENT_FUNDS", error_details={"reason": "requested_size_unavailable"},
            outcome=dict(executed_base_quantity="0", executed_quote_quantity="0", fees=[]),
        ))
        failed = agent_post(key="after-success")
        self.assertEqual(failed.status_code, 200)
        self.assertEqual(failed.json()["status"], "FAIL")
        self.assertEqual(failed.json()["error_code"], "INSUFFICIENT_FUNDS")
        self.assertEqual(failed.json()["reason"], "requested_size_unavailable")
        self.assertEqual(failed.json()["outcome"]["executed_base_quantity"], "0")
        self.assertIsNone(failed.json()["accounting_summary"])

    def _agent_revision(self, operation, revision, update):
        """Record Worker-shaped revisions without calling a venue."""
        message = str(uuid4())
        with connection.cursor() as cur:
            cur.execute("""
                INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,recorded_at,
                    operation_id,revision,trader_id,submission_key,client_order_id,payload)
                SELECT s.stream_id,s.account_ref,%s,s.next_seq,m.type,statement_timestamp(),
                       m.operation_id,%s,m.trader_id,m.submission_key,m.client_order_id,m.payload || %s::jsonb
                FROM v2.streams s JOIN v2.messages m ON m.stream_id=s.stream_id
                WHERE m.operation_id=%s AND m.revision=1
            """, [message, revision, json.dumps(update), operation])
            movements = (("SELL_DISPOSAL", "ETH", "-0.05"), ("CASH", "USDT", "4.99")) if update["status"] == "SUCCESS" else ()
            for index, (reason, asset, delta) in enumerate(movements):
                cur.execute("""
                    INSERT INTO v2.messages(stream_id,message_id,seq,type,parent_message_id,split_index,payload)
                    SELECT stream_id,%s,next_seq+%s,'LotMovement',%s,%s,%s::jsonb FROM v2.streams
                """, [str(uuid4()), index + 1, message, index, json.dumps(dict(reason=reason, asset=asset, quantity_delta=delta))])
            cur.execute("UPDATE v2.streams SET next_seq=next_seq+%s", [1 + len(movements)])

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
                    "UNKNOWN": '{"status":"UNKNOWN","observed_execution":{"order_id":"42","executed_base_quantity":"0.1","secret":"hidden"}}',
                    "SUCCESS": '{"status":"SUCCESS","outcome":{"order_id":"42","fills":[{"trade_id":17,"base_quantity":"0.1","secret":"hidden"}]},"accounting_summary":{"child_count":2}}',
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
            restored = self.login_again()
            page = restored.get(PAGE)
            self.assertContains(page, state)
            self.assertNotContains(page, "Enviar solicitud")
            if state != "SUCCESS":
                self.assertEqual(restored.post(SUBMIT, dict(request_id=self.op, new="yes")).status_code, 409)
            if state == "UNKNOWN":
                self.assertEqual(current["order_id"], "42")
                self.assertIsNone(current["outcome"])
                self.assertEqual(current["observed_execution"]["executed_base_quantity"], "0.1")
                self.assertNotIn("secret", current["observed_execution"])
        self.assertEqual(current["outcome"]["fills"], [{"trade_id": 17, "base_quantity": "0.1"}])
        self.assertEqual(current["movements"][0]["delta"], "-10")
        self.assertEqual(current["accounting_summary"]["child_count"], 2)
        self.assertEqual(self.client.post(SUBMIT, self.data).json(), current)
        self.assertContains(restored.get(PAGE, {"symbol": "BTCUSDT"}), "Saldo V2 no disponible")

    def test_unrelated_draft_cannot_skip_the_current_intent(self):
        from core import trader

        self.client.post(SUBMIT, self.data)
        with self.assertRaises(trader.Conflict):
            trader.publish(self.user.pk, str(uuid4()), "ETHUSDT", "10")
        other = operator("separate@example.org")
        client = Client()
        client.force_login(other)
        other_id = client.get(PAGE).context["request_id"]
        self.assertNotEqual(other_id, self.op)
        self.assertEqual(client.post(SUBMIT, dict(self.data, request_id=other_id)).status_code, 202)
        self.assertEqual(self.login_again().get(PAGE).context["request_id"], self.op)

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
            cur.execute("UPDATE v2.streams SET next_seq=7")
        self.assertContains(self.login_again().get(PAGE), "BUY_PAUSED")
        self.assertRedirects(self.client.post(SUBMIT, new), PAGE)
        self.assertNotEqual(self.client.get(PAGE).context["request_id"], self.op)
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 400)
        second = self.client.get(PAGE).context["request_id"]
        another = self.login_again()
        self.assertContains(another.get(PAGE), "BUY_PAUSED")
        self.assertEqual(another.post(SUBMIT, dict(self.data, request_id=second)).status_code, 400)
        self.assertRedirects(another.post(SUBMIT, new), PAGE)
        self.assertEqual(another.get(PAGE).context["request_id"], second)
        for client in [self.client, another]:
            self.assertEqual(client.post(SUBMIT, dict(self.data, request_id=second)).status_code, 202)
        self.assertEqual(self.login_again().get(PAGE).context["request_id"], second)
        with connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM v2.messages WHERE revision=1")
            self.assertEqual(cur.fetchone(), (2,))

    def test_only_fresh_anchored_balances_for_this_target(self):
        with connection.cursor() as cur:
            cur.execute("""
                CREATE TABLE v2.projections(stream_id uuid, cursor bigint, state_hash text, state json);
                UPDATE v2.messages SET recorded_at=now();
                UPDATE v2.messages SET payload='{"symbol_catalog":{"markets":[
                    {"symbol":"ETHUSDT","base_asset":"ETH","quote_asset":"USDT"}]}}'
                    WHERE seq=1;
                INSERT INTO v2.projections
                  SELECT stream_id,1,NULL,
                    '{"account_ref":"fixture","balances":{"USDT":"90","ETH":"0.4"},"watermark":1}'::json
                  FROM v2.streams;
                UPDATE v2.projections SET state_hash=encode(sha256(convert_to(state::text,'UTF8')),'hex');
                UPDATE v2.messages SET accounting_state_hash=(SELECT state_hash FROM v2.projections)
                    WHERE seq=1
            """)
            def check():
                return self.client.get(PAGE, {"symbol": "ETHUSDT"})

            page = check()
            self.assertContains(page, "90 USDT")
            self.assertContains(page, "0.4 ETH")
            self.assertContains(page, "Salud del Worker · sin verificar")
            self.assertFalse(BotControl.objects.exists())
            cur.execute("UPDATE v2.messages SET recorded_at=now() - interval '1 hour'")
            self.assertContains(check(), "Saldo V2 no disponible")
            cur.execute("UPDATE v2.messages SET recorded_at=now()")
            cur.execute("UPDATE v2.projections SET state_hash=repeat('0',64)")
            self.assertContains(check(), "Saldo V2 no disponible")
            cur.execute("UPDATE v2.messages SET accounting_state_hash=repeat('0',64)")
            self.assertContains(check(), "Saldo V2 no disponible")


@TARGET
class InternalControl(TestCase):
    url = '/bot/internal-buy/'

    def setUp(self):
        self.owner = operator()
        self.client.force_login(self.owner)
        self.global_buy = BotControl.objects.create(pk=1, is_paused=True)

    def test_auth_csrf_and_method(self):
        self.assertEqual(Client().post(self.url).status_code, 302)
        locked = Client(enforce_csrf_checks=True)
        locked.force_login(self.owner)
        self.assertEqual(locked.post(self.url, {'action': 'OFF'}).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'action': 'bad'}).status_code, 400)
        self.client.force_login(operator("reader@example.org", staff=False))
        self.assertEqual(self.client.post(self.url, {'action': 'ON'}).status_code, 403)
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_no_implicit_run_or_ack(self):
        from core.models import AppSetting

        self.assertContains(self.client.get(self.url), 'Sin configurar')
        self.assertEqual(self.client.post(self.url, {'action': 'refresh'}).status_code, 409)
        self.assertEqual(self.client.post(self.url, {'action': 'OFF'}).status_code, 302)
        first = AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value
        self.assertTrue(first.startswith('OFF:'))
        with patch('core.trader._journal', side_effect=DatabaseError):
            page = self.client.get(self.url)
            self.assertContains(page, 'Solicitado · OFF')
            self.assertContains(page, 'Sin evidencia')
            self.assertNotContains(page, 'Aplicado · OFF')
            self.assertEqual(self.client.get(PAGE).status_code, 503)
        self.client.post(self.url, {'action': 'refresh', 'symbol': 'ETHUSDT'})
        changed = AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value
        self.assertNotEqual(first, changed)
        self.assertTrue(changed.startswith('OFF:') and changed.endswith(':ETHUSDT'))
        self.global_buy.refresh_from_db()
        self.assertTrue(self.global_buy.is_paused)
        self.assertEqual(self.client.post(self.url, {'action': 'ON'}).status_code, 400)
        self.assertEqual(AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value, changed)
        self.assertEqual(self.client.post(self.url, {'action': 'ON', 'confirm': 'yes'}).status_code, 409)
        with patch('core.trader_evidence.runtime_receipt', return_value=None):
            token = self.client.get(self.url).context['on_token']
        self.assertEqual(self.client.post(self.url, {'action': 'ON', 'confirm': 'yes', 'on_token': token}).status_code, 302)
        self.assertContains(self.client.get(self.url), 'Solicitado · ON')

    @override_settings(DEBUG=False)
    def test_receipt_read_logs_sanitized_failures(self):
        self.assertEqual(self.client.post(self.url, {'action': 'OFF'}).status_code, 302)
        private = 'postgresql://operator:password@private-journal/db'
        cases = [
            ('connection', '08001', 'could not connect'),
            ('authentication', None, 'password authentication failed'),
            ('authentication', '28P01', 'access rejected'),
            ('permissions', '42501', 'access rejected'),
            ('timeout', None, 'timeout expired'),
            ('timeout', '57014', 'canceling statement due to statement timeout'),
        ]
        for reason, sqlstate, detail in cases:
            with self.subTest(reason=reason, sqlstate=sqlstate):
                cause = Exception(f'{detail}: {private}')
                cause.pgcode = sqlstate
                error = OperationalError(str(cause))
                error.__cause__ = cause
                with patch('core.trader_evidence.runtime_receipt', side_effect=error), \
                        self.assertLogs('core.views', level='WARNING') as captured:
                    page = self.client.get(self.url)
                self.assertContains(page, 'Sin evidencia')
                self.assertIsNone(page.context['receipt'])
                self.assertEqual(len(captured.output), 1)
                warning = captured.output[0]
                self.assertIn('event=v2_evidence_error', warning)
                self.assertIn('stage=read', warning)
                self.assertIn(f'reason={reason}', warning)
                self.assertIn(f'sqlstate={sqlstate or "unknown"}', warning)
                self.assertIn('exception_class=OperationalError', warning)
                self.assertIn('app_version=', warning)
                self.assertNotIn(private, warning)
                self.assertIsNone(captured.records[0].exc_info)

    @override_settings(DEBUG=False)
    def test_receipt_validation_logs_exception_without_receipt_contents(self):
        from django.utils import timezone
        from core.models import AppSetting

        self.assertEqual(self.client.post(self.url, {'action': 'OFF'}).status_code, 302)
        value = AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value
        now = timezone.now()
        private = 'private malformed receipt value'
        data = dict(receipt_data(value, self.global_buy, now), completed_at=private)
        with patch('core.trader_evidence.runtime_receipt', return_value=(data, now, 10, now)), \
                self.assertLogs('core.views', level='WARNING') as captured:
            page = self.client.get(self.url)
        self.assertTrue(page.context['invalid'])
        self.assertIsNone(page.context['receipt'])
        self.assertNotContains(page, 'Aplicado · OFF')
        self.assertEqual(len(captured.output), 1)
        warning = captured.output[0]
        self.assertIn('event=v2_evidence_error', warning)
        self.assertIn('stage=validation', warning)
        self.assertIn('reason=validation', warning)
        self.assertIn('exception_class=ValueError', warning)
        self.assertNotIn(private, warning)
        self.assertNotIn(value, warning)
        self.assertIsNone(captured.records[0].exc_info)

    def test_on_cannot_replay_after_applied_off(self):
        from django.utils import timezone
        from core.models import AppSetting

        self.global_buy.is_paused = False
        self.global_buy.save()
        form = dict(action='ON', confirm='yes', on_token=self.client.get(self.url).context['on_token'])
        with override_settings(V2_STREAM_ID=str(uuid4())):
            self.assertEqual(self.client.post(self.url, form).status_code, 409)
        self.assertEqual(self.client.post(self.url, form).status_code, 302)
        self.assertEqual(self.client.post(self.url, form).status_code, 409)
        self.client.post(self.url, {'action': 'OFF', 'symbol': 'ETHUSDT'})
        setting = AppSetting.objects.get(key='v2.internal_buy.' + STREAM)
        now = timezone.now()
        data = dict(receipt_data(setting.value, self.global_buy, now), global_state='RUN')
        with patch('core.trader_evidence.runtime_receipt', return_value=(data, now, 10, now)) as read:
            self.assertContains(self.client.get(self.url), 'Aplicado · OFF')
            self.assertEqual(self.client.post(self.url, form).status_code, 409)
            self.assertContains(self.client.get(self.url), 'Aplicado · OFF')
            read.return_value = (dict(data, version=1), now, 10, now)
            self.assertNotContains(self.client.get(self.url), 'Aplicado · OFF')
        self.assertEqual(AppSetting.objects.get(pk=setting.pk).value, setting.value)

    def test_missing_global_reads_never_initialize_run(self):
        from dashboard.dashboard_read_model import _get_bot_control

        self.global_buy.delete()
        self.assertIsNone(_get_bot_control())
        self.assertEqual(self.client.get('/bot/status/').status_code, 503)
        self.assertFalse(BotControl.objects.exists())
        self.assertTrue(BotControl().is_paused)

    def test_journal_deadlines(self):
        from django_render.settings import journal_options

        opts = journal_options({'sslmode': 'require', 'options': '-c search_path=django,public'})
        self.assertEqual(opts['sslmode'], 'require')
        self.assertLessEqual(opts['connect_timeout'], 5)
        self.assertIn('statement_timeout=5000', opts['options'])
        self.assertIn('lock_timeout=2000', opts['options'])
        self.assertIn('idle_in_transaction_session_timeout=4000', opts['options'])
        self.assertIn("idle_session_timeout=15000", opts["options"])
        self.assertIn('search_path=django,public', opts['options'])
        self.assertLessEqual(opts['tcp_user_timeout'], 8000)

    def test_bounded_stall_is_ambiguous_and_never_queues_more_work(self):
        from threading import Event
        from unittest.mock import Mock
        from core import trader

        close = Event()
        release = Event()
        connection_stub = Mock()
        connection_stub.close.side_effect = close.set
        late = []

        def stalled():
            release.wait(2)
            trader._check_deadline()
            late.append(True)

        with patch.object(trader, 'connections', {'v2': connection_stub}), \
                patch.object(trader, '_JOURNAL_SECONDS', 0.05):
            try:
                with self.assertRaises(DatabaseError):
                    trader.bounded(stalled)
            finally:
                release.set()
                self.assertTrue(close.wait(1))
        self.assertFalse(late)

    def test_stale_missing_malformed_and_changed_global_control(self):
        from datetime import timedelta
        from django.utils import timezone
        from core.models import AppSetting

        self.client.post(self.url, {'action': 'OFF', 'symbol': 'ETHUSDT'})
        value = AppSetting.objects.get(key='v2.internal_buy.' + STREAM).value
        now = timezone.now()
        data = receipt_data(value, self.global_buy, now)
        with patch('core.trader_evidence.runtime_receipt', return_value=None) as read:
            self.assertContains(self.client.get(self.url), 'Aplicación pendiente')
            for bad in [dict(worker_cycle=0), dict(release=None), dict(request='different'),
                        dict(commitments='NaN'), dict(pending_buy_count=False),
                        dict(completed_at=(now - timedelta(seconds=61)).isoformat())]:
                read.return_value = ({**data, **bad}, now, 10, now)
                self.assertNotContains(self.client.get(self.url), 'Aplicado · OFF')
            read.return_value = (data, now, 10, now + timedelta(seconds=61))
            self.assertContains(self.client.get(self.url), 'vencida')
            read.return_value = (data, now, 10, now)
            self.assertContains(self.client.get(self.url), 'Global observado · PAUSE')
            self.global_buy.is_paused = False
            self.global_buy.save()
            self.assertContains(self.client.get(self.url), 'Global observado · sin verificar')


def receipt_data(value, control, now):
    from datetime import timedelta

    return dict(kind='V2_RUNTIME', version=2, request=value, release='a' * 40,
                inventory='matched', worker_cycle=5, completed_at=now.isoformat(),
                suspended=False, global_state='PAUSE', global_observed_at=now.isoformat(),
                global_version=(control.updated_at - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1),
                pending_buy_count=0, submitting_or_unknown_buy_count=0, submitting_count=0, unknown_count=0,
                commitments='0', journal_usdt='100', free_slots=2, max_positions=6, unpriced=1,
                anchor=1, positions=4, active_lots=5, reviewed=True, blocked=False, asset='ETH', quantity=None,
                exchange=dict(free='99', at=(now - timedelta(seconds=70)).isoformat()))
