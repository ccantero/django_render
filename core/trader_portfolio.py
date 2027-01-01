"""Serve the verified compact V2 publication through its restricted reader role."""

import re
import sys
from decimal import Decimal
from functools import cache
from threading import BoundedSemaphore
from types import SimpleNamespace

from django.conf import settings
from django.db import DatabaseError, connections

import core
from core import trader

_ALIAS = "v2_portfolio"
_SLOTS = BoundedSemaphore(1)


@cache
def canonical_reader():
    source = settings.BASE_DIR / "vendor" / "binancebot" / "src"
    if not (source / "v2" / "portfolio_snapshot_service.py").is_file():
        raise ImportError("Pinned BinanceBot checkout is missing")
    if str(source) not in sys.path:
        sys.path.append(str(source))
    # The pinned reader imports BinanceBot's core.decimal_utils by its
    # upstream name. Django's core package retains first lookup priority.
    shared_core = str(source / "core")
    if shared_core not in core.__path__:
        core.__path__.append(shared_core)
    from v2 import portfolio_snapshot_service
    return portfolio_snapshot_service


def _unavailable(reason, *, stream=None, account=None):
    return {
        "status": "UNAVAILABLE", "reason": reason, "stream_id": stream, "account_ref": account,
        "publication": None, "accounting": {"status": "UNAVAILABLE", "request_metadata": "UNAVAILABLE"},
        "operational": {"status": "UNAVAILABLE"},
        "financials": dict(total_equity_usdt=None, realized_pnl_usdt=None, unrealized_pnl_usdt=None,
                           reason="not_in_compact_evidence"),
    }


def read(*, report_busy=False):
    try:
        stream, account = trader.target()
    except DatabaseError:
        return _unavailable("portfolio_target_unconfigured")

    def unavailable(reason):
        return _unavailable(reason, stream=stream, account=account)

    if not settings.V2_PORTFOLIO_DATABASE_URL:
        return unavailable("portfolio_disabled")
    pin = settings.V2_INITIAL_STATE_SHA256
    if _ALIAS not in connections or not re.fullmatch(r"[0-9a-f]{64}", pin):
        return unavailable("portfolio_reader_unconfigured")
    try:
        service = canonical_reader()
        max_age = int(settings.V2_PORTFOLIO_MAX_AGE_SECONDS)
        config = SimpleNamespace(max_positions=int(settings.V2_PORTFOLIO_MAX_POSITIONS),
                                 dust_min_notional_usdt=settings.V2_PORTFOLIO_DUST_MIN_NOTIONAL_USDT)
        service._online_threshold(config, max_age, service.DEFAULT_DETAIL_LIMIT)
    except ImportError:
        return unavailable("portfolio_reader_unavailable")
    except (TypeError, ValueError, ArithmeticError):
        return unavailable("portfolio_reader_unconfigured")

    try:
        result = trader.bounded_read_or_write(_ALIAS, _SLOTS, 8, _read, service, stream, account, pin, config, max_age)
    except trader.JournalBusy:
        return unavailable("portfolio_reader_busy" if report_busy else "portfolio_database_unavailable")
    except DatabaseError:
        return unavailable("portfolio_database_unavailable")

    result.update(stream_id=stream, account_ref=account)
    published = result["publication"]
    accounting = result["accounting"]
    market = result["operational"]
    if published is None:
        result.update(status="UNAVAILABLE", reason=market["reason"])
        return result

    now = service.parse_timestamp(result["generated_at"])
    age = now - service.parse_timestamp(published["published_at"])
    published["freshness"] = "FRESH" if service._observation_is_current(age, max_age) else "STALE"
    published["max_age_seconds"] = max_age
    if accounting["status"] != "VERIFIED":
        result.update(status="UNAVAILABLE", reason=accounting["reason"])
    elif (accounting["request_metadata"] != "VERIFIED" or market["status"] != "FRESH"
          or published["freshness"] != "FRESH" or result["buy_eligibility"] is None):
        result.update(status="DEGRADED", reason="partial_or_stale_evidence")
    else:
        result.update(status="AVAILABLE", reason=None)

    # A scope can have a usable mark and complete remaining cost independently.
    # This display difference uses the reader's two decimals from that same scope.
    if result["holdings"]:
        with service.decimal_arithmetic():
            for holding in result["holdings"]["detail"]:
                for scope in holding["scopes"].values():
                    value, cost = scope["value_usdt"], scope["cost_basis_usdt"]
                    scope["market_value_minus_cost_usdt"] = (
                        format(Decimal(value) - Decimal(cost), "f") if value is not None and cost is not None else None
                    )
    return result


def _read(service, stream, account, pin, config, max_age):
    db = trader.bounded_connection(_ALIAS)
    try:
        return service.read_remote_portfolio(db.connection, stream, account, pin, config, max_age=max_age)
    except service.psycopg.Error as exc:
        raise DatabaseError("portfolio read failed") from exc


def trader_response(result):
    """Expose portfolio economics and the queue without other Traders' identities."""
    result = result.copy()
    if publication := result["publication"]:
        result["publication"] = {key: publication[key] for key in
                                 ("version", "published_at", "freshness", "max_age_seconds")}
    if requests := result.get("requests"):
        result["requests"] = requests | {"detail": [
            {key: row[key] for key in ("type", "status", "symbol")} for row in requests["detail"]
        ]}
    if lots := result.get("lots"):
        result["lots"] = lots | {"detail": [
            {key: row[key] for key in ("asset", "scope", "remaining_quantity", "cost_basis_usdt", "known_cost_basis_usdt")}
            for row in lots["detail"]
        ]}
    result["buy_candidate_evidence"] = {
        "status": "UNAVAILABLE", "reason": "candidate_symbols_not_in_compact_evidence",
        "admission_authority": "worker",
    }
    return result
