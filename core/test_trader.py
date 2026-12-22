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
            "fixture", 3, "3be9b8e1-7411-4674-957d-ae897ed59152", "pwa-test-trader",
            dict(BUY, reason="Confirmed manual PWA BUY"), datetime(2026, 12, 15, tzinfo=UTC), 42,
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
                self.assertEqual(method(path).status_code, code)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.owner)
        self.assertEqual(csrf.post(SUBMIT).status_code, 403)
        self.assertEqual(self.client.get(SUBMIT).status_code, 405)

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
        self.assertContains(page, "Estado solicitado · RUN")
        self.assertContains(page, "Salud del Worker · sin verificar")
        self.assertContains(page, "Saldo V2 no disponible")
        self.assertNotContains(page, "journal_usdt")
        self.assertContains(page, "Enviar solicitud")

    @override_settings(V2_STREAM_ID="")
    def test_no_implicit_target(self):
        self.assertEqual(self.client.get(PAGE).status_code, 503)


def credentials(**tokens):
    return json.dumps({name: hashlib.sha256(value.encode()).hexdigest() for name, value in tokens.items()})


ALPHA, BETA, DIAG = (uuid4().hex for _ in range(3))
AGENTS = override_settings(V2_TRADER_TOKEN_HASHES=credentials(alpha=ALPHA, beta=BETA),
                           BOT_DIAGNOSTICS_API_TOKEN=DIAG)
BUY = dict(operation="BUY", symbol="ETHUSDT", quote_budget="10")
SELL = dict(operation="SELL", symbol="ETHUSDT", planned_to_sell="0.2")
KEY = str(uuid4())


def agent(token=ALPHA):
    return Client(enforce_csrf_checks=True, HTTP_AUTHORIZATION="Bearer " + token)


def send(body, key=KEY, token=ALPHA):
    return agent(token).post(SUBMIT, body, content_type="application/json", HTTP_IDEMPOTENCY_KEY=key)


@AGENTS
class AgentAccess(TestCase):
    def test_agent_wire_vectors(self):
        # Matched against BinanceBot acdc7ad Request.canonical_body and shape_error.
        from core.trader import _payload

        for intent, expected in [
            (BUY, "b8dce9a71d1e69b371d0c1cea4d4e0378398a87d1d86255a623131224e37a950"),
            (SELL, "33511a860a0985bc8c7a2b95487f7e9df377de6dce41aee6a11aee94b1781200"),
        ]:
            payload, digest = _payload(
                "fixture", "agent", "3be9b8e1-7411-4674-957d-ae897ed59152", "agent-alpha",
                intent, datetime(2026, 12, 15, tzinfo=UTC), 42,
            )
            self.assertEqual(digest, expected)
            self.assertEqual(payload["client_order_id"], "V2HPU3RYLUCFDHJFL5V2EX5VMRKI")

    @override_settings(V2_STREAM_ID="")
    def test_disabled_journal_never_claims_publication(self):
        for response in (send(BUY), agent().get(status_url(uuid4()))):
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"error": "journal_unavailable"})

    def test_bearer_is_endpoint_scoped(self):
        for token in (DIAG, "", uuid4().hex):
            response = send(BUY, token=token)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response["WWW-Authenticate"], "Bearer")
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(agent(token).get(status_url(uuid4())).status_code, 401)
        self.assertEqual(agent().get("/api/bot/health").status_code, 401)
        self.assertEqual(agent().get("/api/bot/inventory/ETHUSDT").status_code, 401)
        for url in (PAGE, "/bot/internal-buy/", "/bot/resume/", "/bot/stop/",
                    "/dashboard/dust/corrections/new/"):
            self.assertIn(agent().get(url).status_code, (302, 403, 405))
            self.assertIn(agent().post(url).status_code, (302, 403))
        for config in ("", "{}", "bad", credentials(alpha=ALPHA, beta=ALPHA), credentials(alpha=DIAG)):
            with override_settings(V2_TRADER_TOKEN_HASHES=config):
                for token in (ALPHA, DIAG):
                    self.assertEqual(send(BUY, token=token).status_code, 401)

    def test_no_session_fallback_or_form_bypass(self):
        staff = agent(DIAG)
        staff.force_login(operator())
        self.assertEqual(staff.post(SUBMIT, BUY).status_code, 401)
        self.assertEqual(agent().post(SUBMIT, BUY).status_code, 415)
        self.assertEqual(Client().post(SUBMIT, BUY, content_type="application/json").status_code, 401)

    def test_reject_untrusted_fields_and_ambiguous_json(self):
        for data in [dict(SELL, **extra) for extra in (
                dict(inventory_scope="HOLD"), dict(protective_trigger={}), dict(intent="PROTECTIVE_EXIT"),
                dict(trader_id="protective-owner"), dict(quote_budget="10"), dict(account_ref="x"),
                dict(planned_to_sell=1), dict(planned_to_sell="0"), dict(context={"clock": "now"}),
                dict(context={"clock": "2026-12-01T00:00:00Z", "observations": [{"price": "4"}]}),
                dict(symbol="USDT"), dict(reason="x"*257))] + [
                    "[]", "{", '{"operation":"BUY","operation":"SELL"}', "x"*8193]:
            self.assertEqual(send(data).status_code, 400)
        self.assertEqual(send(BUY, key="").status_code, 400)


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

    @AGENTS
    def test_agent_concurrent_and_lost_response(self):
        barrier = Barrier(2)
        context = dict(clock="2026-12-17T10:00:01Z",
                       observations=[dict(observed_at="2026-12-17T10:00:00Z", price="100")])
        body = dict(SELL, context=context, reason="reduce exposure")

        def submit(_):
            try:
                barrier.wait(timeout=5)
                return send(body).json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            left, right = pool.map(submit, range(2))
        self.assertEqual(left, right)
        self.assertEqual(left["status"], "PENDING")
        self.assertEqual(left["trader_id"], "agent-alpha")
        self.assertEqual(left["planned_to_sell"], "0.2")
        self.assertEqual(left["operation"], "SELL")
        url = status_url(left["operation_id"])
        self.assertEqual(agent().get(url).json(), left)
        self.assertEqual(agent(BETA).get(url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)
        with override_settings(V2_ACCOUNT_REF="other"):
            self.assertEqual(agent().get(url).status_code, 404)
        with override_settings(V2_STREAM_ID=str(uuid4())):
            self.assertEqual(agent().get(url).status_code, 404)
        with connection.cursor() as cur:
            cur.execute("SELECT next_seq FROM v2.streams")
            self.assertEqual(cur.fetchone(), (6,))
            cur.execute("SELECT type,payload::text,body_hash FROM v2.messages WHERE seq=5")
            kind, raw, digest = cur.fetchone()
            self.assertEqual(kind, "SellRequest")
            payload = json.loads(raw)
            requested = payload["requested"]
            self.assertEqual(requested["inventory_scope"], "TRADING")
            self.assertEqual(requested["intent"], "DISCRETIONARY")
            self.assertEqual(requested["context"]["observations"], context["observations"])
            self.assertEqual(requested["context"]["clock"], context["clock"])
            self.assertEqual(requested["decision_watermark"], 2)
            canonical = {k: payload[k] for k in ("account_ref", "trader_id", "trader_version",
                                                  "submission_key", "requested")}
            encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
            self.assertEqual(digest, hashlib.sha256(encoded).hexdigest())
        for change in (BUY, SELL, dict(body, symbol="BTCUSDT"), dict(body, planned_to_sell="0.1"),
                       dict(body, reason="other"), dict(body, context=dict(context, observations=[]))):
            conflict = send(change)
            self.assertEqual(conflict.status_code, 409)
            self.assertEqual(conflict.json()["error"], "IDEMPOTENCY_CONFLICT")
        rotated = uuid4().hex
        with override_settings(V2_TRADER_TOKEN_HASHES=credentials(alpha=rotated)):
            self.assertEqual(send(body).status_code, 401)
            self.assertEqual(send(body, token=rotated).json(), left)
        # Discard the entire HTTP response. Retry with a fresh client and the same key.
        send(BUY, token=BETA)
        recovered = send(BUY, token=BETA).json()
        self.assertNotEqual(left["operation_id"], recovered["operation_id"])
        self.assertEqual(recovered["quote_budget"], "10")
        self.assertEqual(recovered["seq"], 6)
        self.assertEqual(recovered["requested"]["context"]["observations"], [])
        with connection.cursor() as cur:
            cur.execute("SELECT next_seq FROM v2.streams")
            self.assertEqual(cur.fetchone(), (7,))
        self.assertEqual(self.client.post(SUBMIT, self.data).status_code, 202)
        self.assertEqual(agent().get(status_url(self.op)).status_code, 404)

    @AGENTS
    def test_agent_latest_revision_and_settlement(self):
        response = send(SELL)
        self.assertEqual(response.status_code, 202)
        url = status_url(response.json()["operation_id"])
        fees = [{"asset": "USDT", "quantity": "0.01"}]
        observed = dict(order_id="42", executed_base_quantity="0.1", fees=fees)
        net = {"ETH": "-0.1", "USDT": "9.99"}
        for revision, (state, extra) in enumerate([
            ("PENDING", dict(admission={"wait_reason": "INSUFFICIENT_INVENTORY"})),
            ("SUBMITTING", {}),
            ("UNKNOWN", dict(observed_execution=observed)),
            ("SUCCESS", dict(outcome=dict(observed, execution_kind="PARTIAL",
                                          executed_quote_quantity="10", exchange_status="CANCELED"),
                             accounting_summary=dict(net_asset_deltas=net, child_count=2))),
        ], 2):
            self.append_revision(5, revision, state, extra)
            latest = agent().get(url).json()
            self.assertEqual((latest["revision"], latest["status"]), (revision, state))
            self.assertEqual(send(SELL).json(), latest)
            if state != "SUCCESS":
                self.assertEqual(send(SELL, key=str(uuid4())).json()["error"], "unresolved_request")
                self.assertIsNone(latest["accounting_summary"])
            if state == "PENDING":
                self.assertEqual(latest["wait_reason"], "INSUFFICIENT_INVENTORY")
            if state == "UNKNOWN":
                self.assertEqual(latest["observed_execution"]["fees"], fees)
                self.assertIsNone(latest["outcome"])
        self.assertEqual(latest["order_id"], "42")
        self.assertEqual(latest["outcome"]["execution_kind"], "PARTIAL")
        self.assertEqual(latest["outcome"]["fees"], fees)
        self.assertEqual(latest["accounting_summary"]["net_asset_deltas"], net)
        self.assertEqual({m["asset"]: m["delta"] for m in latest["movements"]}, net)
        self.assertEqual([m["split_index"] for m in latest["movements"]], [0, 1])
        key = str(uuid4())
        buy = send(BUY, key=key).json()
        self.append_revision(buy["seq"], 2, "FAIL", dict(error_code="BUY_PAUSED",
                             error_details={"reason": "paused"}, outcome={"executed_base_quantity": "0",
                             "executed_quote_quantity": "0", "fees": []}))
        rejected = send(BUY, key=key).json()
        self.assertEqual((rejected["status"], rejected["error_code"], rejected["reason"]),
                         ("FAIL", "BUY_PAUSED", "paused"))
        self.assertEqual(send(SELL).json(), latest)

    def append_revision(self, initial, revision, state, extra):
        with connection.cursor() as cur:
            cur.execute("""
                INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,
                    operation_id,revision,trader_id,submission_key,client_order_id,payload)
                SELECT m.stream_id,m.account_ref,%s,s.next_seq,type,operation_id,%s,trader_id,
                    submission_key,client_order_id,payload || %s::jsonb
                FROM v2.messages m JOIN v2.streams s USING(stream_id) WHERE m.seq=%s
            """, [str(uuid4()), revision, json.dumps(dict(extra, status=state)), initial])
            cur.execute("UPDATE v2.streams SET next_seq=next_seq+1")
            if state == "SUCCESS":
                cur.execute("""
                    INSERT INTO v2.messages(stream_id,seq,type,parent_message_id,split_index,payload)
                    SELECT stream_id,seq+idx,'LotMovement',message_id,idx-1,data::jsonb
                    FROM v2.messages CROSS JOIN (VALUES
                      (1,'{"reason":"SELL","asset":"ETH","quantity_delta":"-0.1"}'),
                      (2,'{"reason":"CASH","asset":"USDT","quantity_delta":"9.99"}')
                    ) child(idx,data) WHERE revision=%s
                """, [revision])
                cur.execute("UPDATE v2.streams SET next_seq=next_seq+2")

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
        with connection.cursor() as cur:
            cur.execute("""
                UPDATE v2.messages SET payload='{"symbol_catalog":{"markets":[
                    {"symbol":"ETHUSDT","base_asset":"ETH","quote_asset":"USDT"}]}}'
                    WHERE seq=1;
                UPDATE v2.messages SET recorded_at=now() WHERE revision=4;
                UPDATE v2.streams SET next_seq=12;
                INSERT INTO v2.messages(stream_id,seq,type,payload)
                    SELECT stream_id,11,'LotMovement','{}'::jsonb FROM v2.streams;
                CREATE TABLE v2.projections(stream_id uuid, cursor bigint, state_hash text, state json);
                INSERT INTO v2.projections
                    SELECT stream_id,11,NULL,json_build_object('account_ref','fixture','watermark',11,
                        'balances',json_build_object('USDT','90','ETH','0.4'),
                        'lots',json_build_object(%s::text,json_build_object(
                            'asset','ETH','quantity','0.1','policy','TRADING')))
                    FROM v2.streams;
                UPDATE v2.projections SET state_hash=encode(sha256(convert_to(state::text,'UTF8')),'hex');
                UPDATE v2.messages SET accounting_state_hash=(SELECT state_hash FROM v2.projections)
                    WHERE seq=11
            """, [self.op])
        page = restored.get(PAGE, {"symbol": "BTCUSDT"})
        self.assertContains(page, "0.4 ETH")
        self.assertContains(page, "Lote de esta compra · 0.1 ETH")
        self.assertContains(page, "Corte contable 11")
        with connection.cursor() as cur:
            cur.execute("UPDATE v2.projections SET cursor=10")
        self.assertContains(restored.get(PAGE, {"symbol": "ETHUSDT"}), "Saldo V2 no disponible")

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
