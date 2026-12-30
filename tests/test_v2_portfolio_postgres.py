"""Opt-in acceptance against a new PostgreSQL 16 container and the pinned reader."""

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
from unittest.mock import patch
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

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_V2_PORTFOLIO_POSTGRES") != "1",
    reason="requires a disposable Docker PostgreSQL instance and optional portfolio installation",
)


@pytest.fixture
def disposable_portfolio(settings, monkeypatch, tmp_path, django_db_blocker, request):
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

    run("run", "-d", "--name", name, "-p", "127.0.0.1::5432",
        "-e", f"POSTGRES_PASSWORD={password}", "-e", "POSTGRES_DB=portfolio_test", "postgres:16")
    try:
        port = run("port", name, "5432/tcp").split(":")[-1]
        server = f"127.0.0.1:{port}/portfolio_test"
        admin_url = f"postgresql://postgres:{password}@{server}"
        reader_url = f"postgresql://portfolio_reader:{reader_password}@{server}"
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
                admin.execute("GRANT CONNECT ON DATABASE portfolio_test TO portfolio_reader")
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
            sample = PortfolioObservation({"balances": balances, "watermark": 1}, marks, now.isoformat(),
                                          1, 1, 0, projection_version=version, rows=rows, inventory_quotes=quotes)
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

    admin, _, service, _, now, admin_url = disposable_portfolio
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
        f"postgresql://tower_test:{password}@{admin_url.split('@', 1)[1]}")
    monkeypatch.setitem(connections.databases, "v2", alias)
    read = control_tower._read_journal
    args = ('v2', control_tower._JOURNAL_SLOT, 6, read, STREAM, "fixture", True)
    assert trader.bounded_read_or_write(*args) == ('ok', True, {'worker': {'version': 1, 'at': now.isoformat()}})
    admin.execute("REVOKE INSERT (payload) ON v2.messages FROM tower_test")
    assert trader.bounded_read_or_write(*args)[1] is False
    admin.execute("DROP TABLE v2.operational_status")
    assert trader.bounded_read_or_write(*args) == ('ok', False, {})
    assert admin.execute("SELECT next_seq FROM v2.streams").fetchone() == (2,)
