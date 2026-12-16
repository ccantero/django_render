import re
from decimal import Decimal

from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from core import trader, trader_evidence
from core.views import _client_wants_html
from dashboard.views import staff_or_superuser_required


def _symbol(value):
    symbol = value.strip().upper()
    if len(symbol) <= 40 and symbol.endswith("USDT") and symbol[:-4].isalnum():
        return symbol
    return ""


def _error(request, code, status):
    if _client_wants_html(request):
        return render(request, "buy.html", {"error": code}, status=status)
    return JsonResponse({"error": code}, status=status)


@never_cache
@staff_or_superuser_required
@require_GET
def buy(request):
    try:
        stream, account = trader.target()
        key = f"buy:{stream}:{account}"
        result = trader.current(request.user.pk)
        candidate = trader.next_operation(request.user.pk, result)
        if result and (not candidate or request.session.get(key) != candidate):
            operation = result["request_id"]
        else:
            operation, result = candidate, None
        if request.session.get(key) != operation:
            request.session[key] = operation
    except DatabaseError:
        return _error(request, "journal_unavailable", 503)
    check = "symbol" in request.GET
    symbol = result.get("symbol") if result else _symbol(request.GET.get("symbol", ""))
    return render(request, "buy.html", {
        "request_id": operation, "result": result, "stream": stream,
        "desired": trader_evidence.desired_state(), "symbol": symbol, "check": check,
        "balances": trader_evidence.balances(symbol, result) if check and symbol else None,
    })


@never_cache
@staff_or_superuser_required
@require_POST
def submit(request):
    data = request.POST
    operation = data.get("request_id")
    try:
        stream, account = trader.target()
        key = f"buy:{stream}:{account}"
        if not operation or request.session.get(key) != operation:
            return _error(request, "invalid_request_id", 400)
        if data.get("new") == "yes":
            previous = trader.current(request.user.pk)
            candidate = trader.next_operation(request.user.pk, previous)
            if not previous or previous["request_id"] != operation or not candidate:
                return _error(request, "unresolved_request", 409)
            request.session[key] = candidate
            return redirect("trader_buy")

        symbol = _symbol(data.get("symbol", ""))
        budget = data.get("quote_budget", "").strip()
        if (data.get("confirm") != "yes" or not symbol
                or not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,18})?", budget)
                or Decimal(budget) <= 0):
            return _error(request, "invalid_buy", 400)
        result = trader.publish(request.user.pk, operation, symbol, budget)
    except trader.Conflict:
        return _error(request, "IDEMPOTENCY_CONFLICT", 409)
    except DatabaseError:
        return _error(request, "journal_unavailable", 503)
    if _client_wants_html(request):
        return redirect("trader_buy")
    return JsonResponse(result, status=202 if result["status"] == "PENDING" else 200)


@never_cache
@staff_or_superuser_required
@require_GET
def status(request, operation):
    try:
        result = trader.lookup(request.user.pk, operation)
    except DatabaseError:
        return JsonResponse({"error": "journal_unavailable"}, status=503)
    if not result:
        return JsonResponse({"error": "not_found"}, status=404)
    return JsonResponse(result)
