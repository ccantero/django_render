import re
from decimal import Decimal
from uuid import uuid4

from django.db import DatabaseError
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from core import trader
from core.views import _client_wants_html
from dashboard.views import staff_or_superuser_required


def _session_key():
    stream, account = trader.target()
    return f"buy:{stream}:{account}"


def _error(request, code, status):
    if _client_wants_html(request):
        return render(request, "buy.html", {"error": code}, status=status)
    return JsonResponse({"error": code}, status=status)


@never_cache
@staff_or_superuser_required
@require_GET
def buy(request):
    try:
        operation = request.session.setdefault(_session_key(), str(uuid4()))
        result = trader.lookup(request.user.pk, operation)
    except DatabaseError:
        return _error(request, "journal_unavailable", 503)
    return render(request, "buy.html", {"request_id": operation, "result": result})


@never_cache
@staff_or_superuser_required
@require_POST
def submit(request):
    data = request.POST
    operation = data.get("request_id")
    try:
        key = _session_key()
        if not operation or request.session.get(key) != operation:
            return _error(request, "invalid_request_id", 400)
        if data.get("new") == "yes":
            previous = trader.lookup(request.user.pk, operation)
            if not previous or previous["status"] not in ("SUCCESS", "FAIL"):
                return _error(request, "unresolved_request", 409)
            request.session[key] = str(uuid4())
            return redirect("trader_buy")

        symbol = data.get("symbol", "").strip().upper()
        budget = data.get("quote_budget", "").strip()
        if (data.get("confirm") != "yes" or not symbol.endswith("USDT")
                or not symbol[:-4].isalnum() or len(symbol) > 40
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
