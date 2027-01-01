"""Staff portfolio activity presentation, never a strategy or admission engine."""

from decimal import Decimal, InvalidOperation, localcontext

from django.utils.dateparse import parse_datetime
from django.utils.timezone import is_aware

from core.trader import TRADER


def _number(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def _percent(numerator, cost):
    if numerator is None or cost is None or cost <= 0:
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        return (numerator / cost * 100).quantize(Decimal("0.01"))


def _signed(number):
    if number is None:
        return None
    # Render a compact, sign-explicit value; the template localizes the decimal.
    return f"{number:+.2f}".replace(".", ",")


def _sign(number):
    return "gain" if number is not None and number > 0 else "loss" if number is not None and number < 0 else ""


def _decision(row):
    outcome = row.get("outcome")
    decision = row.get("selected_decision") or row.get("decision")
    if outcome == "PUBLISHED":
        trigger = {"STOP_LOSS": "SL", "TAKE_PROFIT": "TP"}.get(decision, "SELL")
        return f"{trigger} publicado · ejecución sin confirmar"
    if outcome in {"INCOMPLETE", "DEFERRED"}:
        return "Evaluación incompleta" if outcome == "INCOMPLETE" else "Evaluación pendiente"
    if outcome == "NO_TRADEABLE_EXIT":
        if decision == "BLOCKED":
            return "Venta bloqueada"
        trigger = {"STOP_LOSS": "SL", "TAKE_PROFIT": "TP"}.get(decision, "Venta")
        fallback = row.get("fallback") or {}
        final_check = row.get("blocker") or fallback.get("precheck") or row.get("precheck")
        if final_check == "min_notional":
            return f"{trigger} bloqueado · mínimo Binance"
        return f"{trigger} no ejecutable"
    if decision == "NO_EXIT_SIGNAL":
        return "Monitoreando SL/TP"
    return {
        "STOP_LOSS": "Stop Loss detectado",
        "TAKE_PROFIT": "Take Profit detectado",
        "TAKE_PROFIT_DISABLED": "Take Profit deshabilitado",
        "EXCLUDED": "Excluida de SELL",
        "BLOCKED": "Venta bloqueada",
        "MISSING_EVIDENCE": "Evaluación incompleta",
    }.get(decision, "SL/TP sin evidencia")


def current_positions(portfolio):
    """Use the canonical capacity lists; only compare cost/mark in the same TRADING scope."""
    if (portfolio.get("accounting") or {}).get("status") != "VERIFIED":
        return None
    eligibility = (portfolio.get("buy_eligibility") or {}).get("capacity_occupying_symbols")
    operational = portfolio.get("operational") or {}
    evidence = operational.get("sell_evidence") or {}
    decisions = {r["asset"]: r for r in evidence.get("detail", [])} if evidence.get("status") == "FRESH" else {}
    holdings = {}
    known_hold_only = set()
    for item in (portfolio.get("holdings") or {}).get("detail", []):
        scope = item.get("scopes", {}).get("TRADING")
        quantity = _number(scope.get("quantity")) if scope else None
        symbol = item.get("symbol") or item["asset"]
        if quantity is not None and quantity > 0:
            holdings[symbol] = (item, scope, quantity)
        else:
            hold = item.get("scopes", {}).get("HOLD") or {}
            hold_quantity = _number(hold.get("quantity"))
            if (scope is None or quantity == 0) and hold_quantity is not None and hold_quantity > 0:
                known_hold_only.add(symbol)

    if eligibility is not None:
        confirmed = set(eligibility["confirmed"])
        uncertain = set(eligibility["with_unknown_reserved"]) - confirmed
        groups = [(sorted(confirmed), "Cupo confirmado"), (sorted(uncertain), "Cupo incierto")]
    elif portfolio.get("holdings") is not None:
        groups = [(sorted(holdings), "Cupo sin verificar")]
    else:
        return None

    result = []
    for symbols, capacity in groups:
        for symbol in symbols:
            if symbol in known_hold_only:
                continue
            item, scope, quantity = holdings.get(symbol, ({}, {}, None))
            value, cost = _number(scope.get("value_usdt")), _number(scope.get("cost_basis_usdt"))
            change = _percent(value - cost, cost) if (
                operational.get("status") in {"FRESH", "PARTIAL"} and value is not None and cost is not None
            ) else None
            row = decisions.get(item.get("asset"))
            status = "SL/TP sin evidencia vigente"
            historical = False
            blocker = None
            if (row and row.get("fresh") is True and row.get("scope") == "TRADING"
                    and row.get("symbol") == symbol and _number(row.get("quantity")) == quantity
                    and row.get("selected_fresh") is not False
                    and (row.get("selected_decision") is None or row.get("selected_fresh") is True)):
                status = _decision(row)
                historical = evidence.get("journal_tip_current") is not True
                blocker = row.get("blocker") if row.get("outcome") in {
                    "NO_TRADEABLE_EXIT", "INCOMPLETE", "DEFERRED", "BLOCKED"
                } else None
            elif not item:
                status = "Detalle de posición no disponible"
            result.append(dict(asset=item.get("asset", symbol), symbol=symbol, capacity=capacity if item else f"{capacity} · alcance no verificado",
                               percent=_signed(change), sign=_sign(change), status=status,
                               historical=historical, blocker=blocker))
    return result


def positions_coverage_incomplete(portfolio, positions):
    """Only assert empty TRADING when the verified scope count proves it."""
    if positions is None:
        return False  # Accounting/holdings unavailable is rendered separately.
    if (portfolio.get("buy_eligibility") or {}).get("capacity_occupying_symbols") is not None:
        return False  # Canonical capacity lists include omitted holding details.
    count = (portfolio.get("holdings") or {}).get("trading_asset_count")
    return type(count) is not int or count != len(positions)


def recent_activity(rows):
    """Format successful settlements only, without inventing missing FIFO PnL."""
    if rows is None:
        return None
    result = []
    for kind, trader_id, symbol, reason, stamp, executed, allocated, pnl, cost_status, fee_status, execution_kind in rows:
        amount = _number(executed)
        if amount is None or amount <= 0:
            continue
        sell = kind == "SellRequest"
        source = {"runtime-threshold": "Bot interno", "protective-owner": "Bot interno",
                  TRADER: "Manual"}.get(trader_id, trader_id or "Trader desconocido")
        if sell:
            action = {"stop_loss_reached": "Stop Loss", "take_profit_reached": "Take Profit",
                      "Confirmed manual PWA SELL": "Manual"}.get(reason, reason or "Motivo desconocido")
            action = f"SELL · {action}"
        else:
            action = "BUY"
        pnl = _number(pnl) if sell and cost_status == fee_status == "KNOWN" else None
        pct = _percent(pnl, _number(allocated))
        try:
            when = parse_datetime(stamp) if stamp else None
        except ValueError:
            when = None
        if when is not None and not is_aware(when):
            when = None
        result.append(dict(symbol=symbol, action=action, source=source, executed_at=when,
                           sell=sell, gross=amount, pnl=pnl, percent=_signed(pct), sign=_sign(pct),
                           reason=reason if not sell else None, execution_kind=execution_kind))
    return result
