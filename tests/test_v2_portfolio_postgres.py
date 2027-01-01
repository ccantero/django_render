"""Opt-in acceptance against disposable PostgreSQL 16 and the pinned reader."""

import json
import os
import resource
import subprocess
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median, quantiles
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import quote
from uuid import uuid4

import dj_database_url
import pytest
from django.db import connections
from django.test import Client

from core import trader_portfolio
from core.test_trader import (
    AGENT_TOKEN, AGENTS, BUY, PAGE, SELL, STREAM, SUBMIT, TARGET, agent_get, agent_post, operator,
)
from core.test_trader_portfolio import PORTFOLIO


def _fixture_database_url(admin, user, password):
    """Use only the connected disposable endpoint and explicit credentials."""
    info = admin.info
    if (info.host != "127.0.0.1" or type(info.port) is not int
            or not 1 <= info.port <= 65535 or info.port == 5432
            or info.dbname not in ("v2_disposable", "portfolio_test")):
        raise ValueError("verified disposable endpoint required")
    return (f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}"
            f"@{info.host}:{info.port}/{info.dbname}")


@pytest.mark.parametrize("native_dsn", [
    "postgresql://127.0.0.1:15432/v2_disposable?user=v2_disposable&password=fixture@outside.invalid:25432/fixture",
    "host=127.0.0.1 port=15432 dbname=v2_disposable user=v2_disposable password='fixture@outside.invalid:25432/fixture'",
    "postgresql://placeholder@127.0.0.1:15432/v2_disposable?user=v2_disposable&password=fixture-secret",
])
def test_fixture_database_urls_keep_verified_endpoint_and_role(native_dsn):
    # The default suite has psycopg2 (libpq); the optional reader uses psycopg3.
    # Parsing a DSN alone does not open a socket.
    from psycopg2.extensions import parse_dsn

    params = parse_dsn(native_dsn)
    admin = SimpleNamespace(info=SimpleNamespace(
        host=params["host"], port=int(params["port"]), dbname=params["dbname"],
        user=params["user"], password=params["password"], dsn=native_dsn))
    assert (admin.info.host, admin.info.port, admin.info.dbname, admin.info.user) == (
        "127.0.0.1", 15432, "v2_disposable", "v2_disposable")
    for user, password in ((admin.info.user, admin.info.password),
                           ("portfolio_reader", "reader%:/@?# +"),
                           ("tower_test", "tower-fixture"),
                           ("activity_test", "activity-fixture")):
        url = _fixture_database_url(admin, user, password)
        assert parse_dsn(url) == dict(host="127.0.0.1", port="15432",
                                      dbname="v2_disposable", user=user, password=password)
        parsed = dj_database_url.parse(url)
        assert (parsed["HOST"], str(parsed["PORT"]), parsed["NAME"], parsed["USER"], parsed["PASSWORD"]) == (
            "127.0.0.1", "15432", "v2_disposable", user, password)
        assert not parsed.get("OPTIONS")


@pytest.mark.parametrize("overrides", [
    {"host": "outside.invalid"}, {"port": 5432}, {"port": 0}, {"dbname": "production"},
])
def test_fixture_database_url_rejects_non_disposable_endpoint(overrides):
    info = SimpleNamespace(**({"host": "127.0.0.1", "port": 15432, "dbname": "v2_disposable"} | overrides))
    with pytest.raises(ValueError, match="verified disposable endpoint required"):
        _fixture_database_url(SimpleNamespace(info=info), "activity_test", "fixture-password")


def _assert_scoped_fixture_connection(admin, journal, user):
    # Docker's published client endpoint is not PostgreSQL's server endpoint.
    # Compare server-side identity on both connections, not libpq's host/port.
    backend = admin.execute("SELECT host(inet_server_addr()), inet_server_port()").fetchone()
    assert journal.execute(
        "SELECT current_user, current_database(), host(inet_server_addr()), inet_server_port()"
    ).fetchone() == (user, admin.info.dbname, *backend)


@pytest.mark.parametrize("backend", [("127.0.0.1", 15432), ("172.18.0.2", 5432)])
def test_scoped_fixture_connection_checks_server_endpoint(backend):
    admin = Mock(info=SimpleNamespace(host="127.0.0.1", port=15432, dbname="portfolio_test"))
    admin.execute.return_value.fetchone.return_value = backend
    journal = Mock()
    identity = ("activity_test", "portfolio_test", *backend)
    journal.execute.return_value.fetchone.return_value = identity
    # Same database and role; the Docker backend address/port can differ
    # from the published loopback address/port used to connect.
    _assert_scoped_fixture_connection(admin, journal, "activity_test")
    for index, wrong in enumerate(("postgres", "other_database", "172.18.0.99", 6543)):
        bad = list(identity)
        bad[index] = wrong
        journal.execute.return_value.fetchone.return_value = tuple(bad)
        with pytest.raises(AssertionError):
            _assert_scoped_fixture_connection(admin, journal, "activity_test")


@pytest.fixture
def disposable_portfolio(settings, monkeypatch, tmp_path, django_db_blocker, request):
    if os.environ.get("RUN_V2_PORTFOLIO_POSTGRES") != "1":
        pytest.skip("requires disposable PostgreSQL and optional portfolio installation")
    service = trader_portfolio.canonical_reader()
    pg = service.psycopg
    from v2.online_portfolio import OnlinePortfolio, PortfolioObservation
    from v2.worker import AccountGuard

    name = f"django-portfolio-test-{uuid4().hex}"
    password, reader_password = uuid4().hex, uuid4().hex
    docker = ["docker", "--host=unix:///var/run/docker.sock"]
    docker_env = {key: val for key, val in os.environ.items()
                  if key not in ("DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_TLS", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH")}

    def run(*args):
        return subprocess.check_output([*docker, *args], env=docker_env, text=True, timeout=60).strip()

    native = os.environ.get("V2_TEST_DATABASE_URL")
    if native is None:
        run("run", "-d", "--name", name, "-p", "127.0.0.1::5432",
            "-e", f"POSTGRES_PASSWORD={password}", "-e", "POSTGRES_DB=portfolio_test", "postgres:16")
    try:
        if native is not None:
            # Reuse the pinned Bot's exact disposable-resource guard. This
            # verifies loopback, role/database, run ID, cluster ID and socket.
            # The external harness owns cleanup; never reuse a seeded instance.
            from v2.development_db import connect_disposable
            admin = connect_disposable(native)
            admin.rollback()
            admin.autocommit = True
            if admin.execute("SELECT 1 FROM pg_namespace WHERE nspname='v2'").fetchone() is not None:
                admin.close()
                raise RuntimeError("native disposable database must be empty")
        else:
            port = run("port", name, "5432/tcp").split(":")[-1]
            server = f"127.0.0.1:{port}/portfolio_test"
            admin_url = f"postgresql://postgres:{password}@{server}"
            deadline = monotonic() + 30
            while True:
                try:
                    admin = pg.connect(admin_url, connect_timeout=2, autocommit=True)
                    if admin.execute("SELECT pg_postmaster_start_time()").fetchone():
                        break
                except pg.OperationalError:
                    if monotonic() >= deadline:
                        raise
                    sleep(.25)
        with closing(admin):
            # Never pass through the input native DSN (or its suffix/options).
            # The connected endpoint is verified by the native guard or is the
            # fresh loopback Docker instance above. Rebuild even the admin URI.
            admin_url = _fixture_database_url(admin, admin.info.user, admin.info.password)
            reader_url = _fixture_database_url(admin, "portfolio_reader", reader_password)
            now = datetime.now(UTC)
            mark_at = (now - timedelta(seconds=20)).isoformat()
            pin = "1" * 64
            opening, state_hash = str(uuid4()), "2" * 64
            account = "fixture"
            admin.execute("CREATE SCHEMA v2")
            migrations = Path(service.__file__).parent / "bootstrap" / "migrations"
            for migration in sorted(migrations.glob("*.sql")):
                with admin.transaction():
                    admin.execute(migration.read_text())
            with admin.transaction():
                admin.execute("INSERT INTO v2.streams(stream_id,account_ref,next_seq) VALUES (%s,%s,2)",
                              (STREAM, account))
                admin.execute("""
                    INSERT INTO v2.messages
                    (stream_id,account_ref,message_id,seq,type,contract_version,accounting_rules_version,
                     recorded_at,payload,accounting_state_hash)
                    VALUES (%s,%s,%s,1,'InitialState','0.0.1','0.0.1',%s,'{"accounting_rules_version":"0.0.1"}',%s)
                """, (STREAM, account, opening, now, state_hash))
                # A large, intentionally uninformative projection state. The consumer
                # can only use the proven cut metadata and the compact publication.
                admin.execute("""
                    INSERT INTO v2.projections(stream_id,cursor,state_hash,state)
                    SELECT %s,1,%s,json_build_object('unused', repeat('x', 8388608))
                """, (STREAM, state_hash))
                admin.execute(pg.sql.SQL("CREATE ROLE portfolio_reader LOGIN PASSWORD {}").format(
                    pg.sql.Literal(reader_password)))
                admin.execute(pg.sql.SQL("GRANT CONNECT ON DATABASE {} TO portfolio_reader").format(
                    pg.sql.Identifier(admin.info.dbname)))
                admin.execute("GRANT USAGE ON SCHEMA v2 TO portfolio_reader")
                admin.execute("GRANT EXECUTE ON FUNCTION v2.read_portfolio_snapshot(uuid,text) TO portfolio_reader")

            version, = admin.execute("""
                SELECT ARRAY[state_hash,tableoid::text,xmin::text,ctid::text] FROM v2.projections WHERE stream_id=%s
            """, (STREAM,)).fetchone()
            config = SimpleNamespace(max_positions=4, dust_min_notional_usdt="5")
            rows = [
                dict(asset="ETH", symbol="ETHUSDT", scope="TRADING", quantity=Decimal("0.125"),
                     basis=Decimal("150"), price=None),
                dict(asset="BNB", symbol="BNBUSDT", scope="HOLD", quantity=Decimal("0.01"), basis=None, price=None),
            ]
            balances = {"USDT": "100", "ETH": "0.125", "BNB": "0.01"}
            mixed_scope = getattr(request, "param", None) == "uncertain_trading"
            if mixed_scope:
                rows.append(dict(asset="ETH", symbol="ETHUSDT", scope="HOLD", quantity=Decimal("1"),
                                 basis=None, price=None))
                balances["ETH"] = "1.125"
            holdings, capacity = service.summarize_holdings(rows, balances, {}, 4, "5", detail_limit=150)
            requests = dict(unresolved_count=1, pending_count=0, submitting_count=1, unknown_count=0,
                            pending_buy_count=0, submitting_or_unknown_buy_count=1, usdt_commitments="10",
                            detail=[dict(operation_id=str(uuid4()), type="BuyRequest", status="SUBMITTING",
                                         symbol="DOTUSDT", seq=1, reason="private fixture")], detail_omitted_count=0)
            capacity.update(reviewed_buy_universe_size=8, busy_buy_symbols=["DOTUSDT"])
            accounting = dict(observed_at=now.isoformat(), journal_tip=1, projection_cursor=1,
                              projection_economic_seq=1, economic_watermark=0, projection_version=version,
                              holdings=holdings, buy_eligibility=capacity, balances=balances, uncovered_fees={},
                              lots=dict(active_count=0, detail=[], detail_omitted_count=0), requests=requests)

            marks = {"ETH": ("1600", mark_at), "BNB": ("600", mark_at)}
            quotes = None
            if mixed_scope:
                quotes = {asset: dict(bid_price=bid, ask_price=ask, bid_quantity="1", ask_quantity="1",
                                      acquired_at=mark_at)
                          for asset, bid, ask in (("ETH", "39", "41"), ("BNB", "600", "600"))}
            sell_decisions = None
            if getattr(request, "param", None) == "sell_activity":
                sell_decisions = (dict(
                    asset="ETH", symbol="ETHUSDT", scope="TRADING", materiality="MATERIAL", quantity="0.125",
                    price="1600", observed_at=mark_at, mark_source="binance-spot-rolling-1m",
                    reference_price="1200", reference_source="v2-committed-known-basis", rule_version="fixture-v1",
                    stop_loss_pct="3", take_profit_pct="5", stop_loss_met=False, take_profit_met=True,
                    decision="TAKE_PROFIT", outcome="NO_TRADEABLE_EXIT", blocker="max_quantity",
                    precheck="min_notional", fallback={"planned_to_sell": "0.125", "precheck": "max_quantity"},
                    selected_trade={"decision": "TAKE_PROFIT", "observed_at": (now - timedelta(seconds=119)).isoformat(),
                                    "mark_source": "binance-last-trade", "economic_watermark": 0},
                ),)
            sample = PortfolioObservation({"balances": balances, "watermark": 1}, marks, now.isoformat(),
                                          1, 1, 0, projection_version=version, rows=rows, inventory_quotes=quotes,
                                          sell_decisions=sell_decisions)
            with (AccountGuard(account, tmp_path) as guard,
                  closing(OnlinePortfolio(tmp_path, STREAM, pin, guard=guard, opening_message_id=opening)) as online):
                side, outcome = ("BUY", "NO_PROPOSAL") if mixed_scope else ("SELL", None)
                raw = online.publish(1, now.isoformat(), outcome, sample, side=side, config=config,
                                     catalog=None, max_age=120, accounting=accounting)
                service.publish_remote_portfolio(admin_url, STREAM, account, json.loads(raw))

                settings.V2_PORTFOLIO_DATABASE_URL = reader_url
                settings.V2_INITIAL_STATE_SHA256 = pin
                settings.V2_PORTFOLIO_MAX_POSITIONS = "4"
                settings.V2_PORTFOLIO_DUST_MIN_NOTIONAL_USDT = "5"
                alias = connections["default"].settings_dict.copy() | dj_database_url.parse(reader_url)
                alias["OPTIONS"] = {"connect_timeout": 3, "options": "-c default_transaction_read_only=on"}
                monkeypatch.setitem(connections.databases, "v2_portfolio", alias)
                with django_db_blocker.unblock(), pg.connect(reader_url, autocommit=True) as reader:
                    yield admin, reader, service, config, now, admin_url
    finally:
        if native is None:
            run("rm", "-fv", name)


@TARGET
@AGENTS
def test_portfolio_postgres_end_to_end(disposable_portfolio, settings, monkeypatch, record_property):
    admin, reader, service, config, now, _ = disposable_portfolio
    headers = {"Authorization": f"Bearer {AGENT_TOKEN}"}
    client = Client()
    clock = now
    read_remote = service.read_remote_portfolio
    monkeypatch.setattr(service, "read_remote_portfolio",
                        lambda *args, **kwargs: read_remote(*args, **kwargs, clock=lambda: clock.isoformat()))

    compact = read_remote(reader, STREAM, "fixture", settings.V2_INITIAL_STATE_SHA256, config,
                          clock=lambda: now.isoformat())
    request = client.get(PORTFOLIO, headers=headers)
    assert request.status_code == 200, request.content
    fresh = request.json()
    for field in ("balances", "capital", "accounting", "operational", "buy_eligibility", "financials"):
        assert fresh[field] == compact[field]
    assert fresh["capital"]["journal_usdt_net_commitments"] == "90"
    assert fresh["buy_eligibility"]["busy_buy_symbols"] == ["DOTUSDT"]
    by_asset = {item["asset"]: item for item in fresh["holdings"]["detail"]}
    assert by_asset["ETH"]["scopes"]["TRADING"]["market_value_minus_cost_usdt"] == "50.000"
    assert by_asset["BNB"]["scopes"]["HOLD"]["cost_basis_usdt"] is None
    assert fresh["financials"]["total_equity_usdt"] is None
    assert fresh["requests"]["detail"] == [{"type": "BuyRequest", "status": "SUBMITTING", "symbol": "DOTUSDT"}]

    for query in ("SELECT state FROM v2.projections", "SELECT payload FROM v2.messages",
                  "SELECT record FROM v2.portfolio_snapshots", "DELETE FROM v2.portfolio_snapshots"):
        with pytest.raises(service.psycopg.errors.InsufficientPrivilege):
            reader.execute(query)
    assert reader.execute(service.REMOTE_PORTFOLIO_QUERY, (STREAM, "other")).fetchone() is None

    timings = []
    for _ in range(30):
        start = monotonic()
        response = client.get(PORTFOLIO, headers=headers)
        timings.append((monotonic() - start) * 1000)
        assert response.status_code == 200, response.content
    measurements = dict(response_bytes=len(response.content), median_ms=round(median(timings), 2),
                        p95_ms=round(quantiles(timings, n=100)[94], 2),
                        process_peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2))
    print("V2 portfolio HTTP measurement", measurements)
    for key, value in measurements.items():
        record_property(key, value)

    # Valuation expires before the accounting observation. A non-economic
    # journal append advances request freshness without changing the projection.
    clock += timedelta(seconds=101)
    stale_market = client.get(PORTFOLIO, headers=headers).json()
    assert stale_market["accounting"]["status"] == "VERIFIED"
    assert stale_market["publication"]["freshness"] == "FRESH"
    assert stale_market["operational"]["status"] == "STALE"
    assert all(not scope["value_usdt"] for row in stale_market["holdings"]["detail"]
               for scope in row["scopes"].values())
    clock = now
    with admin.transaction():
        admin.execute("""
            INSERT INTO v2.messages
                (stream_id,account_ref,message_id,seq,type,contract_version,accounting_rules_version,recorded_at,payload)
            VALUES (%s,'fixture',%s,2,'Reconciliation','0.0.1','0.0.1',%s,'{}')
        """, (STREAM, str(uuid4()), now))
        admin.execute("UPDATE v2.streams SET next_seq=3 WHERE stream_id=%s", (STREAM,))
    stale_requests = client.get(PORTFOLIO, headers=headers).json()
    assert stale_requests["accounting"]["status"] == "VERIFIED"
    assert stale_requests["accounting"]["request_metadata"] == "STALE"
    assert stale_requests["requests"] is None
    assert stale_requests["capital"]["journal_usdt_net_commitments"] is None

    clock += timedelta(seconds=121)
    stale = client.get(PORTFOLIO, headers=headers)
    assert stale.status_code == 503
    assert stale.json()["accounting"]["status"] == "STALE"
    assert stale.json()["publication"]["freshness"] == "STALE"
    clock = now
    admin.execute("""
        UPDATE v2.portfolio_snapshots
        SET record=jsonb_set(record::jsonb,'{receipt,accounting,balances,USDT}','"NaN"'::jsonb)::text
    """)
    bad = client.get(PORTFOLIO, headers=headers)
    assert bad.status_code == 503
    assert bad.json()["reason"] == "publication_unverified"
    assert bad.json()["holdings"] is None
    admin.execute("DELETE FROM v2.portfolio_snapshots")
    missing = client.get(PORTFOLIO, headers=headers)
    assert missing.status_code == 503
    assert missing.json()["reason"] == "no_snapshot"

    # The disposable database exists; a nonexistent database on the same
    # local listener tests bounded connection failure without an external host.
    monkeypatch.setitem(connections.databases["v2_portfolio"], "NAME", "absent_portfolio_database")
    start = monotonic()
    unavailable = client.get(PORTFOLIO, headers=headers)
    assert unavailable.status_code == 503
    assert unavailable.json()["reason"] == "portfolio_database_unavailable"
    assert monotonic() - start < 8.5


@pytest.mark.django_db
@pytest.mark.parametrize("disposable_portfolio", ["uncertain_trading"], indirect=True)
@TARGET
@AGENTS
def test_scoped_capacity_renders_uncertainty_with_current_whole_asset_mark(disposable_portfolio, monkeypatch):
    admin, _, _, _, _, journal_url = disposable_portfolio
    journal = connections["default"].settings_dict.copy() | dj_database_url.parse(journal_url)
    monkeypatch.setitem(connections.databases, "v2", journal)
    client = Client()
    response = client.get(PORTFOLIO, headers={"Authorization": f"Bearer {AGENT_TOKEN}"})
    assert response.status_code == 200, response.content
    portfolio = response.json()
    assert portfolio["status"] == "AVAILABLE"
    assert portfolio["accounting"]["status"] == "VERIFIED"
    assert portfolio["operational"]["status"] == "FRESH"
    assert portfolio["holdings"]["unknown_valuation_count"] == 0
    eligibility = portfolio["buy_eligibility"]
    assert eligibility["unknown_valuation_capacity_symbols"] == ["ETHUSDT"]
    assert eligibility["effective_occupied_positions"] == dict(exact=None, lower=0, upper=1)
    assert eligibility["free_position_slots"] == dict(exact=None, lower=3, upper=4)

    client.force_login(operator())
    page = client.get(PAGE)
    html = page.content.decode()
    assert page.status_code == 200, page.context.get("error")
    assert "3–4 de 4" in html
    assert "Cupos TRADING confirmados · 0" in html
    assert "Activos TRADING con cupo incierto · 1" in html
    assert "Valoraciones vigentes" in html
    assert admin.execute("SELECT next_seq FROM v2.streams").fetchone() == (2,)


@pytest.mark.django_db(transaction=True)
@TARGET
@AGENTS
def test_disposable_trader_publication_and_recovery(disposable_portfolio, monkeypatch, settings):
    admin, _, _, _, _, writer_url = disposable_portfolio
    writer = connections["default"].settings_dict.copy() | dj_database_url.parse(writer_url)
    monkeypatch.setitem(connections.databases, "v2", writer)

    reader_url = settings.V2_PORTFOLIO_DATABASE_URL
    settings.V2_PORTFOLIO_DATABASE_URL = ""
    # Existing external intents keep their wire behavior, idempotency and isolation.
    buy = agent_post(BUY)
    assert buy.status_code == 202, buy.content
    sell = agent_post(SELL, key="independent-sell")
    assert sell.status_code == 202, sell.content
    assert sell.json()["requested"]["inventory_scope"] == "TRADING"
    assert agent_post(BUY).json() == buy.json()
    assert agent_get(sell.json()["operation_id"]).json() == sell.json()
    assert agent_post(SELL).status_code == 409

    settings.V2_PORTFOLIO_DATABASE_URL = reader_url
    owner = operator()
    client = Client()
    client.force_login(owner)
    page = client.get(PAGE)
    assert "Vender ETH" in page.content.decode()
    assert page.context["portfolio"]["status"] == "DEGRADED"  # Journal-only advances made the request cut stale.
    operation = page.context["request_id"]
    form = dict(request_id=operation, operation="SELL", symbol="ETHUSDT", base_quantity="0.025", confirm="yes")
    settings.V2_PORTFOLIO_DATABASE_URL = ""
    rejected = client.post(SUBMIT, form)
    assert rejected.status_code == 503, rejected.content
    assert rejected.json()["error"] == "portfolio_unavailable"
    assert admin.execute("SELECT 1 FROM v2.messages WHERE operation_id=%s", (operation,)).fetchone() is None
    settings.V2_PORTFOLIO_DATABASE_URL = reader_url
    pending = client.post(SUBMIT, form)
    assert pending.status_code == 202, pending.content
    settings.V2_PORTFOLIO_DATABASE_URL = ""
    restarted = Client()
    restarted.force_login(owner)
    assert restarted.get(PAGE).context["result"]["operation_id"] == operation
    with patch.object(trader_portfolio, "read", side_effect=AssertionError("Recovery queried the portfolio")):
        assert restarted.post(SUBMIT, form).json() == pending.json()
        assert restarted.get(f"/api/traders/requests/{operation}/").json() == pending.json()
    conflicting = restarted.post(SUBMIT, form | {"operation": "BUY", "quote_budget": "20"})
    assert conflicting.status_code == 409
    kind, inventory_scope, intent = admin.execute("""
        SELECT type, payload->'requested'->>'inventory_scope', payload->'requested'->>'intent'
        FROM v2.messages WHERE stream_id=%s AND operation_id=%s AND revision=1
    """, (STREAM, operation)).fetchone()
    assert (kind, inventory_scope, intent) == ("SellRequest", "TRADING", "DISCRETIONARY")

    for index in range(6):
        extra = agent_post(BUY, key=f"rate-{index}")
        assert extra.status_code == 202, extra.content
    backpressure = agent_post(SELL, key="rate-blocked")
    assert backpressure.status_code == 429, backpressure.content
    assert backpressure.json()["reason"] == "rate_limit"
    assert agent_post(BUY).json() == buy.json()


def test_control_tower_reads_current_evidence_using_scoped_journal_role(disposable_portfolio, monkeypatch):
    from core import control_tower, trader

    admin, _, service, _, now, _ = disposable_portfolio
    pg = service.psycopg
    # Exercise the table from the pinned migration before checking legacy-schema fallback.
    admin.execute("INSERT INTO v2.operational_status VALUES (%s, 'worker', %s::jsonb)",
                  (STREAM, json.dumps(dict(version=1, at=now.isoformat()))))
    password = uuid4().hex
    admin.execute(pg.sql.SQL("CREATE ROLE tower_test LOGIN PASSWORD {}").format(pg.sql.Literal(password)))
    admin.execute("GRANT USAGE ON SCHEMA v2 TO tower_test")
    admin.execute("GRANT SELECT (stream_id, account_ref, next_seq, accounting_rules_version), "
                  "UPDATE (next_seq) ON v2.streams TO tower_test")
    admin.execute("GRANT SELECT ON v2.operational_status TO tower_test")
    for right, columns in [('SELECT', control_tower.READ_COLUMNS), ('INSERT', control_tower.PUBLICATION_COLUMNS)]:
        admin.execute(pg.sql.SQL("GRANT {} ({}) ON v2.messages TO tower_test").format(
            pg.sql.SQL(right), pg.sql.SQL(', ').join(map(pg.sql.Identifier, columns))))
    alias = connections["default"].settings_dict.copy() | dj_database_url.parse(
        _fixture_database_url(admin, "tower_test", password))
    monkeypatch.setitem(connections.databases, "v2", alias)
    read = control_tower._read_journal
    args = ('v2', control_tower._JOURNAL_SLOT, 6, read, STREAM, "fixture", True)
    assert trader.bounded_read_or_write(*args) == ('ok', True, {'worker': {'version': 1, 'at': now.isoformat()}})
    admin.execute("REVOKE INSERT (payload) ON v2.messages FROM tower_test")
    assert trader.bounded_read_or_write(*args)[1] is False
    admin.execute("DROP TABLE v2.operational_status")
    assert trader.bounded_read_or_write(*args) == ('ok', False, {})
    assert admin.execute("SELECT next_seq FROM v2.streams").fetchone() == (2,)



@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("disposable_portfolio", ["sell_activity"], indirect=True)
@TARGET
@AGENTS
def test_staff_activity_uses_raw_v2_and_bounded_canonical_journal(disposable_portfolio, monkeypatch, record_property):
    from core import control_tower, trader

    admin, _, service, _, now, _ = disposable_portfolio
    pg = service.psycopg
    password = uuid4().hex
    admin.execute(pg.sql.SQL("CREATE ROLE activity_test LOGIN PASSWORD {}").format(pg.sql.Literal(password)))
    admin.execute("GRANT USAGE ON SCHEMA v2 TO activity_test")
    admin.execute("GRANT SELECT (stream_id, account_ref, next_seq, accounting_rules_version) ON v2.streams TO activity_test")
    admin.execute(pg.sql.SQL("GRANT SELECT ({}) ON v2.messages TO activity_test").format(
        pg.sql.SQL(", ").join(map(pg.sql.Identifier, control_tower.READ_COLUMNS))))
    journal_url = _fixture_database_url(admin, "activity_test", password)
    monkeypatch.setitem(connections.databases, "v2",
                        connections["default"].settings_dict.copy() | dj_database_url.parse(journal_url))

    # Sparse journal: one older SUCCESS outside the bounded tail plus
    # three successes, including a partial SELL, a BUY and unknown basis.
    def settlement(seq, kind, symbol, reason, execution, known=True):
        payload = dict(status="SUCCESS", requested=dict(symbol=symbol, reason=reason),
                       outcome=dict(executed_quote_quantity="10.5", executed_at_end=now.isoformat(),
                                    execution_kind=execution),
                       accounting_summary=dict(allocated_cost_usdt="10" if known else None,
                                               realized_pnl_usdt="0.5" if known else None,
                                               cost_status="KNOWN" if known else "UNKNOWN", fee_cost_status="KNOWN"))
        admin.execute("""
            INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,contract_version,
                accounting_rules_version,recorded_at,operation_id,revision,trader_id,submission_key,client_order_id,
                body_hash,payload)
            VALUES (%s,'fixture',%s,%s,%s,'0.0.1','0.0.1',%s,%s,3,'activity-trader',%s,%s,'fixture',%s::jsonb)
        """, (STREAM, uuid4(), seq, kind, now, uuid4(), f"key-{seq}", f"order-{seq}", json.dumps(payload)))

    settlement(2, "SellRequest", "OLDERUSDT", "stop_loss_reached", "FULL")
    admin.execute("""
        INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,contract_version,
                                accounting_rules_version,recorded_at,payload)
        SELECT %s,'fixture',gen_random_uuid(),n,'Reconciliation','0.0.1','0.0.1',%s,'{}'
        FROM generate_series(3, 10001) AS n
    """, (STREAM, now))
    settlement(10002, "SellRequest", "PARTIALUSDT", "take_profit_reached", "PARTIAL")
    settlement(10003, "BuyRequest", "BUYUSDT", "momentum", "FULL")
    settlement(10004, "SellRequest", "UNKNOWNUSDT", "stop_loss_reached", "FULL", known=False)
    admin.execute("""
        INSERT INTO v2.messages(stream_id,account_ref,message_id,seq,type,contract_version,
                                accounting_rules_version,recorded_at,payload)
        VALUES (%s,'fixture',gen_random_uuid(),10005,'Reconciliation','0.0.1','0.0.1',%s,
                '{"kind":"CORRECTION","correction_id":"later-cost-correction"}')
    """, (STREAM, now))
    admin.execute("UPDATE v2.streams SET next_seq=10006 WHERE stream_id=%s", (STREAM,))
    admin.execute("ANALYZE v2.messages")

    with pg.connect(journal_url) as journal:
        _assert_scoped_fixture_connection(admin, journal, "activity_test")
        plan = journal.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + trader._RECENT_OPERATIONS_SQL,
                               (STREAM, "fixture")).fetchone()[0][0]
        def nodes(node):
            yield node
            for child in node.get("Plans", []):
                yield from nodes(child)
        scans = [node for node in nodes(plan["Plan"]) if node.get("Relation Name") == "messages"]
        assert len(scans) == 1
        scan = scans[0]
        assert scan["Node Type"] in ("Index Scan", "Index Only Scan")
        assert scan["Scan Direction"] == "Backward" and scan["Actual Rows"] <= 512
        record_property("history_journal_rows", scan["Actual Rows"])
        record_property("history_plan_ms", plan["Execution Time"])
        record_property("history_shared_blocks", plan["Plan"].get("Shared Hit Blocks", 0)
                        + plan["Plan"].get("Shared Read Blocks", 0))
        print("bounded history EXPLAIN", scan["Actual Rows"], plan["Execution Time"],
              plan["Plan"].get("Shared Hit Blocks"), plan["Plan"].get("Shared Read Blocks"))

    clock = now
    read_remote = service.read_remote_portfolio
    monkeypatch.setattr(service, "read_remote_portfolio",
                        lambda *args, **kwargs: read_remote(*args, **kwargs, clock=lambda: clock.isoformat()))
    client = Client()
    client.force_login(operator())
    page = client.get(PAGE)
    assert page.status_code == 200, page.content
    html = page.content.decode()
    assert "TP no ejecutable" in html and "max_quantity" in html
    assert "TP bloqueado · mínimo Binance" not in html
    assert "Historial parcial" in html and "OLDERUSDT" not in html
    assert "Ejecución parcial" in html and "momentum" in html and "originalmente liquidado" in html
    assert "+5,00%" in html and "Sin PnL" in html
    by_symbol = {row["symbol"]: row for row in page.context["recent_activity"]}
    assert by_symbol["PARTIALUSDT"]["execution_kind"] == "PARTIAL"
    assert by_symbol["PARTIALUSDT"]["percent"] == "+5,00"
    assert by_symbol["UNKNOWNUSDT"]["pnl"] is None
    clock += timedelta(seconds=2)
    expired = client.get(PAGE).content.decode()
    assert "SL/TP sin evidencia vigente" in expired
    assert "TP no ejecutable" not in expired
    assert admin.execute("SELECT next_seq FROM v2.streams").fetchone() == (10006,)
