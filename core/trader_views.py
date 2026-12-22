import re
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from django.db import DatabaseError, IntegrityError, transaction
from django.utils.crypto import constant_time_compare, salted_hmac
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from core import trader, trader_agent, trader_evidence
from core.models import AppSetting, BotControl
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
        result = trader.bounded(trader.current, request.user.pk)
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
    try:
        balances = trader.bounded(trader_evidence.balances, symbol, result) if check and symbol else None
    except DatabaseError:
        balances = None
    return render(request, "buy.html", {
        "request_id": operation, "result": result, "stream": stream,
        "desired": trader_evidence.desired_state(), "symbol": symbol, "check": check,
        "balances": balances,
    })


@never_cache
@csrf_exempt
@sensitive_variables("authorization")
def submit(request):
    # JSON and explicit API attempts cannot fall back to Django session credentials.
    authorization = request.headers.get("Authorization", "").split()
    if (request.content_type == "application/json" or "Idempotency-Key" in request.headers
            or (len(authorization) == 2 and trader_agent.TOKEN.fullmatch(authorization[1]))):
        return _submit_agent(request)
    return _submit_form(request)


def _unauthorized():
    return JsonResponse({"error": "unauthorized"}, status=401, headers={"WWW-Authenticate": "Bearer"})


@require_POST
def _submit_agent(request):
    trader_id = trader_agent.bearer_trader(request)
    if trader_id is None:
        return _unauthorized()
    if request.content_type != "application/json":
        return JsonResponse({"error": "unsupported_media_type"}, status=415)
    key = request.headers.get("Idempotency-Key", "")
    if not trader_agent.IDEMPOTENCY_KEY.fullmatch(key):
        return JsonResponse({"error": "invalid_idempotency_key"}, status=400)
    raw = request.read(trader_agent.MAX_BODY + 1)
    if len(raw) > trader_agent.MAX_BODY:
        return JsonResponse({"error": "request_too_large"}, status=413)
    try:
        intention = trader_agent.intention(raw)
    except (ValueError, RecursionError, OverflowError):
        return JsonResponse({"error": "invalid_request"}, status=400)
    try:
        result = trader.bounded(trader.publish_agent, trader_id, key, intention)
    except trader.Conflict:
        return JsonResponse({"error": "IDEMPOTENCY_CONFLICT"}, status=409)
    except trader.UnresolvedRequest as exc:
        return JsonResponse({"error": "unresolved_request", "operation_id": str(exc)}, status=409)
    except DatabaseError:
        return JsonResponse({"error": "journal_unavailable"}, status=503)
    code = 200 if result["status"] in ("SUCCESS", "FAIL") else 202
    location = reverse("trader_status", kwargs={"operation": result["operation_id"]})
    return JsonResponse(result, status=code, headers={"Location": location})


@csrf_protect
@staff_or_superuser_required
@require_POST
def _submit_form(request):
    data = request.POST
    operation = data.get("request_id")
    try:
        stream, account = trader.target()
        key = f"buy:{stream}:{account}"
        if not operation or request.session.get(key) != operation:
            return _error(request, "invalid_request_id", 400)
        if data.get("new") == "yes":
            previous = trader.bounded(trader.current, request.user.pk)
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
        result = trader.bounded(trader.publish, request.user.pk, operation, symbol, budget)
    except trader.Conflict:
        return _error(request, "IDEMPOTENCY_CONFLICT", 409)
    except DatabaseError:
        return _error(request, "journal_unavailable", 503)
    if _client_wants_html(request):
        return redirect("trader_buy")
    return JsonResponse(result, status=202 if result["status"] == "PENDING" else 200)


@never_cache
def status(request, operation):
    if "Authorization" in request.headers or (
        request.headers.get("Accept") == "application/json" and not request.user.is_authenticated
    ):
        return _status_agent(request, operation)
    return _status_session(request, operation)


@require_GET
def _status_agent(request, operation):
    trader_id = trader_agent.bearer_trader(request)
    if trader_id is None:
        return _unauthorized()
    return _request_status(trader.lookup_agent, trader_id, operation)


@staff_or_superuser_required
@require_GET
def _status_session(request, operation):
    return _request_status(trader.lookup, request.user.pk, operation)


def _request_status(lookup, owner, operation):
    try:
        result = trader.bounded(lookup, owner, operation)
    except DatabaseError:
        return JsonResponse({"error": "journal_unavailable"}, status=503)
    if not result:
        return JsonResponse({"error": "not_found"}, status=404)
    return JsonResponse(result)


def _on_token(operator, stream, setting):
    # A missing row and every stored generation have distinct authorizations.
    generation = 'missing' if setting is None else 'present:' + setting.value
    return salted_hmac('internal-buy-on', f'{operator}:{stream}:{generation}', algorithm='sha256').hexdigest()


@never_cache
@staff_or_superuser_required
@require_http_methods(["GET", "POST"])
def internal_buy(request):
    """Persist producer intent separately from the global control version."""
    context = {}
    reading_receipt = False
    try:
        stream, account = trader.target()
        key = 'v2.internal_buy.' + stream
        context['stream'] = stream
        if request.method == 'POST':
            action = request.POST.get('action')
            raw = request.POST.get('symbol', '').strip()
            symbol = _symbol(raw)
            if (action not in ('ON', 'OFF', 'refresh') or (raw and not symbol)
                    or (action == 'ON' and request.POST.get('confirm') != 'yes')):
                return HttpResponseBadRequest()
            with transaction.atomic():
                existing = AppSetting.objects.select_for_update().filter(key=key).first()
                if action == 'ON' and not constant_time_compare(
                        request.POST.get('on_token', ''), _on_token(request.user.pk, stream, existing)):
                    return HttpResponse('Control actualizado. Volvé a verificar y confirmar.', status=409)
                initial_on = action == 'ON' and existing is None
                if action == 'refresh':
                    if not existing or not _internal_state(existing.value):
                        return HttpResponse(status=409)
                    action = _internal_state(existing.value)
                values = dict(value=f'{action}:{uuid4()}:{symbol}',
                              description=f'V2 internal BUY · operator {request.user.pk}')
                if initial_on:
                    # An absent row cannot be locked. Never overwrite a concurrent first OFF.
                    try:
                        with transaction.atomic():
                            AppSetting.objects.create(key=key, **values)
                    except IntegrityError:
                        return HttpResponse('Control actualizado. Volvé a verificar y confirmar.', status=409)
                else:
                    AppSetting.objects.update_or_create(key=key, defaults=values)
            return redirect('internal_buy')

        setting = AppSetting.objects.filter(key=key).first()
        context['on_token'] = _on_token(request.user.pk, stream, setting)
        global_buy = BotControl.get_solo()
        context['global_buy'] = global_buy
        if setting and (state := _internal_state(setting.value)):
            context.update(state=state, changed=setting.updated_at, symbol=setting.value.split(':')[2])
            reading_receipt = True
            row = trader.bounded(trader_evidence.runtime_receipt, stream, account, setting.value)
            reading_receipt = False
            if row:
                context['receipt'] = trader_evidence.verified_receipt(row, setting.value, global_buy)
                context['invalid'] = not context['receipt']
            else:
                context['pending'] = timedelta(0) <= timezone.now() - setting.updated_at < timedelta(seconds=60)
                context['invalid'] = not context['pending']
            # A different operator may have changed intent during the journal read.
            if (not AppSetting.objects.filter(key=key, value=setting.value).exists()
                    or global_buy and not BotControl.objects.filter(
                        pk=1, is_paused=global_buy.is_paused, updated_at=global_buy.updated_at).exists()):
                return redirect('internal_buy')
    except (DatabaseError, ValueError) as exc:
        if reading_receipt:
            trader_evidence.log_receipt_error('read', exc)
        context.update(unavailable=True, receipt=None)
        if request.method == 'POST':
            return render(request, 'internal_buy.html', context, status=503)
    return render(request, 'internal_buy.html', context)


def _internal_state(value):
    try:
        state, nonce, symbol = value.split(':')
        if (state in ('ON', 'OFF') and str(UUID(nonce)) == nonce
                and (not symbol or _symbol(symbol) == symbol)):
            return state
    except ValueError:
        pass
    return None
