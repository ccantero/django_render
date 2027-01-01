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
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from core import trader, trader_activity, trader_agent, trader_evidence, trader_portfolio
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
    portfolio = trader_portfolio.read()
    positions = trader_activity.current_positions(portfolio)
    context = {"portfolio": portfolio, "desired": trader_evidence.desired_state(),
               "current_positions": positions, "recent_activity": None,
               "positions_coverage_incomplete": trader_activity.positions_coverage_incomplete(portfolio, positions)}
    try:
        stream, account = trader.target()
        setting = AppSetting.objects.filter(key="v2.internal_buy." + stream).first()
        context.update(
            internal_state=_internal_state(setting.value) if setting else None,
            on_token=_on_token(request.user.pk, stream, setting),
        )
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
        return render(request, "buy.html", context | {"error": "journal_unavailable"}, status=503)
    try:
        history = trader.bounded(trader.recent_operations)
        if history is not None:
            rows, context["history_partial"] = history
            context["recent_activity"] = trader_activity.recent_activity(rows)
    except DatabaseError:
        # Optional history cannot invalidate the existing portfolio or controls.
        pass
    return render(request, "buy.html", context | {
        "request_id": operation, "result": result, "stream": stream,
        "symbol": _symbol(request.GET.get("symbol", "")),
    })


@never_cache
@csrf_exempt
def submit(request):
    # JSON and explicit API attempts cannot fall back to Django session credentials.
    if ("Authorization" in request.headers or request.content_type == "application/json"
            or "Idempotency-Key" in request.headers):
        return _agent_request(request, _submit_agent)
    return _submit_form(request)


def _agent_request(request, view, *args):
    trader_id = trader_agent.bearer_trader(request)
    if trader_id is None:
        return JsonResponse({"error": "unauthorized"}, status=401, headers={"WWW-Authenticate": "Bearer"})
    return view(request, trader_id, *args)


@never_cache
@csrf_exempt
def portfolio(request):
    return _agent_request(request, _portfolio_agent)


@require_GET
def _portfolio_agent(request, trader_id):
    result = trader_portfolio.trader_response(trader_portfolio.read())
    return JsonResponse(result, status=503 if result["status"] == "UNAVAILABLE" else 200)


@require_POST
def _submit_agent(request, trader_id):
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
    except trader.PublicationBackpressure as exc:
        return JsonResponse({"error": "publication_backpressure", "reason": exc.reason},
                            status=429, headers={"Retry-After": str(exc.retry_after)})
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
        side = data.get("operation", "BUY")
        amount = data.get("base_quantity" if side == "SELL" else "quote_budget", "").strip()
        if (data.get("confirm") != "yes" or not symbol
                or side not in ("BUY", "SELL") or not trader_agent.AMOUNT.fullmatch(amount)
                or (side == "SELL" and data.get("inventory_scope", "TRADING") != "TRADING")
                or Decimal(amount) <= 0):
            return _error(request, "invalid_buy" if side == "BUY" else "invalid_sell", 400)
        publish = trader.publish_sell if side == "SELL" else trader.publish
        result = trader.bounded(publish, request.user.pk, operation, symbol, amount)
    except trader.PortfolioUnavailable:
        return _error(request, "portfolio_unavailable", 503)
    except trader.Conflict:
        return _error(request, "IDEMPOTENCY_CONFLICT", 409)
    except DatabaseError:
        return _error(request, "journal_unavailable", 503)
    if _client_wants_html(request):
        return redirect(reverse("trader_buy") + "#operation")
    return JsonResponse(result, status=202 if result["status"] == "PENDING" else 200)


@never_cache
@csrf_exempt
def status(request, operation):
    if "Authorization" in request.headers or (
        request.headers.get("Accept") == "application/json" and not request.user.is_authenticated
    ):
        return _agent_request(request, _status_agent, operation)
    return _status_session(request, operation)


@require_GET
def _status_agent(request, trader_id, operation):
    return _request_status(trader.lookup_agent, trader_id, operation)


@csrf_protect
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
            return redirect('trader_buy' if request.POST.get('return_to') == 'portfolio' else 'internal_buy')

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


@never_cache
@staff_or_superuser_required
@require_GET
def control_tower(request):
    from core import control_tower as status

    return render(request, 'control_tower.html', {'capabilities': status.collect()})
