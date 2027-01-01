"""Credential and JSON validation for the external Trader HTTP interface."""

import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from uuid import UUID

from django.conf import settings
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_variables


MAX_BODY = 65536
TOKEN = re.compile(r"trader_v1_[A-Za-z0-9_-]{43}")
IDEMPOTENCY_KEY = re.compile(r"[A-Za-z0-9._:-]{1,128}")
AMOUNT = re.compile(r"[0-9]{1,20}(?:\.[0-9]{1,18})?")
TIMESTAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate JSON field")
    return value


@lru_cache(maxsize=1)
def _credentials(raw, stream, account):
    try:
        config = json.loads(raw, object_pairs_hook=_object)
        if (type(config) is not dict or set(config) != {"stream_id", "account_ref", "traders"}
                or not account.strip() or config["account_ref"] != account
                or not isinstance(config["stream_id"], str) or UUID(config["stream_id"]) != UUID(stream)
                or type(config["traders"]) is not dict):
            return None
        credentials = {}
        for name, digests in config["traders"].items():
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name) or not isinstance(digests, list) or not digests:
                return None
            for digest in digests:
                if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest) or digest in credentials:
                    return None
                credentials[digest] = f"agent:{name}"
        return credentials
    except (ValueError, RecursionError):
        return None


def credential_status():
    """Check whether the same credential configuration used by the API is usable."""
    raw = settings.TRADER_API_TOKEN_DIGESTS
    if not raw.strip():
        return "disabled"
    credentials = _credentials(raw, settings.V2_STREAM_ID, settings.V2_ACCOUNT_REF)
    if credentials is None:
        return "invalid"
    return "enabled" if credentials else "disabled"


@sensitive_variables("authorization", "parts", "token", "candidate", "digest")
def bearer_trader(request):
    authorization = request.headers.get("Authorization", "")
    if len(authorization) > 512:
        return None
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not TOKEN.fullmatch(parts[1]):
        return None
    token = parts[1]
    if constant_time_compare(token, settings.BOT_DIAGNOSTICS_API_TOKEN.strip()):
        return None
    candidate = hashlib.sha256(token.encode("ascii")).hexdigest()
    credentials = _credentials(settings.TRADER_API_TOKEN_DIGESTS, settings.V2_STREAM_ID, settings.V2_ACCOUNT_REF)
    for digest, trader_id in (credentials or {}).items():
        if constant_time_compare(candidate, digest):
            return trader_id
    return None


def _reject_number(_):
    raise ValueError("use a decimal string")


def _validate_json(value, depth=0):
    if depth > 12:
        raise ValueError("JSON nesting exceeds limit")
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError("invalid JSON string")
        value.encode("utf-8")  # PostgreSQL JSONB requires valid Unicode scalar values.
    elif isinstance(value, dict):
        for key, item in value.items():
            _validate_json(key, depth + 1)
            _validate_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _validate_json(item, depth + 1)


def _timestamp(value):
    if not isinstance(value, str) or not TIMESTAMP.fullmatch(value):
        raise ValueError("expected timestamp with UTC offset")
    return datetime.fromisoformat(value).astimezone(UTC)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_context(value):
    if not isinstance(value, dict) or set(value) != {
        "clock", "economic_watermark", "versions", "observations", "finding_ids",
        "missing_inputs", "positions", "policy_version",
    }:
        raise ValueError("expected V2 decision context")
    clock = _timestamp(value["clock"])
    watermark = value["economic_watermark"]
    versions = value["versions"]
    if (type(watermark) is not int or not 0 <= watermark <= 2**63 - 1
            or not isinstance(versions, dict) or set(versions) != {"config", "model", "prompt"}
            or any(item is not None and not _text(item) for item in versions.values())
            or not _text(value["policy_version"])):
        raise ValueError("invalid context metadata")
    for key in ("observations", "finding_ids", "missing_inputs", "positions"):
        if not isinstance(value[key], list):
            raise ValueError("invalid context collection")
    if (not all(_text(item) for item in value["missing_inputs"])
            or not all(isinstance(item, dict) for item in value["positions"])):
        raise ValueError("invalid context evidence")
    for finding in value["finding_ids"]:
        if not isinstance(finding, str):
            raise ValueError("invalid finding ID")
        UUID(finding)
    for row in value["observations"]:
        if not isinstance(row, dict) or _timestamp(row.get("observed_at")) > clock:
            raise ValueError("observation must be dated at or before the supplied clock")
        if "price" in row and (not isinstance(row["price"], str) or not AMOUNT.fullmatch(row["price"])):
            raise ValueError("invalid observation price")


def intention(raw):
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                      parse_float=_reject_number, parse_constant=_reject_number)
    _validate_json(data)
    if not isinstance(data, dict) or data.get("operation") not in ("BUY", "SELL"):
        raise ValueError("expected BUY or SELL")
    side = data["operation"]
    amount_key = "quote_budget" if side == "BUY" else "base_quantity"
    if set(data) - {"operation", "symbol", amount_key, "reason", "context"}:
        raise ValueError("unsupported request field")
    symbol, amount = data.get("symbol"), data.get(amount_key)
    if not (_text(symbol) and len(symbol) <= 40 and isinstance(amount, str) and AMOUNT.fullmatch(amount)):
        raise ValueError("invalid symbol or amount")
    symbol = symbol.strip().upper()
    if len(symbol) > 40 or not symbol.endswith("USDT") or not symbol[:-4].isalnum() or not Decimal(amount):
        raise ValueError("expected USDT symbol and positive amount")
    # Equal decimal amounts and symbol spelling denote the same intention.
    amount = format(Decimal(amount), "f")
    if "." in amount:
        amount = amount.rstrip("0").rstrip(".")
    reason = data.get("reason", "External agent request")
    if not _text(reason) or len(reason) > 512:
        raise ValueError("invalid reason")
    context = data.get("context")
    if "context" in data:
        _validate_context(context)
    result = dict(operation=side, symbol=symbol, reason=reason, context=context)
    if side == "BUY":
        result["quote_budget"] = amount
    else:
        result.update(planned_to_sell=amount, inventory_scope="TRADING", intent="DISCRETIONARY")
    return result
