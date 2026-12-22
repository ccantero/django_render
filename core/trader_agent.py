"""Endpoint-local credentials and ordinary external Trader input."""

import hashlib
import hmac
import json
import re
from datetime import datetime
from decimal import Decimal

from django.conf import settings


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def authenticate(request):
    parts = request.headers.get("Authorization", "").split()
    if (len(parts) != 2 or parts[0].lower() != "bearer"
            or not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", parts[1])):
        return None
    candidate = parts[1].encode()
    if hmac.compare_digest(candidate, settings.BOT_DIAGNOSTICS_API_TOKEN.strip().encode()):
        return None
    try:
        tokens = json.loads(settings.V2_TRADER_TOKEN_HASHES, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None
    if not isinstance(tokens, dict):
        return None
    digest = hashlib.sha256(candidate).hexdigest()
    seen = set()
    identity = None
    for label, expected in tokens.items():
        if (not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", label)
                or not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected)
                or expected in seen):
            return None
        seen.add(expected)
        if hmac.compare_digest(digest, expected):
            identity = "agent-" + label
    return identity


def _amount(value):
    if (not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,18})?", value)
            or Decimal(value) <= 0):
        raise ValueError


def _clock(value):
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        raise ValueError
    return datetime.fromisoformat(value)


def _validate_context(context):
    if not isinstance(context, dict) or set(context) != {"clock", "observations"}:
        raise ValueError
    clock = _clock(context["clock"])
    rows = context["observations"]
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"observed_at", "price"}
                or _clock(row["observed_at"]) > clock):
            raise ValueError
        _amount(row["price"])


def parse(request):
    key = request.headers.get("Idempotency-Key", "")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key):
        raise ValueError
    if not 0 < int(request.META.get("CONTENT_LENGTH") or 0) <= 8192:
        raise ValueError
    data = json.loads(request.body.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(data, dict) or data.get("operation") not in ("BUY", "SELL"):
        raise ValueError
    size = "quote_budget" if data["operation"] == "BUY" else "planned_to_sell"
    if data.keys() - {"operation", "symbol", size, "context", "reason"}:
        raise ValueError
    symbol = data.get("symbol")
    if not isinstance(symbol, str) or not re.fullmatch("[A-Z0-9]{1,36}USDT", symbol):
        raise ValueError
    _amount(data.get(size))
    if "context" in data:
        _validate_context(data["context"])
    if "reason" in data:
        reason = data["reason"]
        if (not isinstance(reason, str) or not reason.strip() or len(reason) > 256
                or not reason.isprintable()):
            raise ValueError
    return key, data
