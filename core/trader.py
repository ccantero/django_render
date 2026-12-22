"""Trusted ordinary BUY/SELL producer for BinanceBot V2. No admission or execution here."""

import base64
import hashlib
import json
import socket
from concurrent.futures import Future
from threading import BoundedSemaphore, Lock, Thread, local
from time import monotonic
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5

from django.conf import settings
from django.db import DatabaseError, connections, transaction

TRADER = "pwa-test-trader"
VERSION = "1"
TTL = 60


class Conflict(Exception):
    pass


class Unresolved(Exception):
    pass


# Server-side deadlines cannot interrupt a silent TCP peer or DNS stall.
# Never queue work behind a stalled connection. One isolated connection per
# invocation, bounded even if the driver is stuck. A lost commit is ambiguous.
_JOURNAL_SLOTS = BoundedSemaphore(2)
_JOURNAL_SECONDS = 12
_local = local()


def _check_deadline():
    if monotonic() >= getattr(_local, "deadline", float("inf")):
        raise DatabaseError("journal deadline reached")


class _JournalSocket:
    """Hold a duplicate descriptor so expiry cannot touch a reused connection."""

    def __init__(self):
        self.lock = Lock()
        self.sock = None

    def attach(self, db):
        if self.sock is not None:
            return
        db.ensure_connection()
        with self.lock:
            _check_deadline()
            try:
                self.sock = socket.fromfd(db.connection.fileno(), socket.AF_INET, socket.SOCK_STREAM)
            except (OSError, ValueError) as exc:
                raise DatabaseError("journal socket unavailable") from exc

    def close(self, *, interrupt=False):
        with self.lock:
            if self.sock is not None:
                try:
                    if interrupt:
                        self.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass  # The server may already have terminated this session.
                finally:
                    self.sock.close()
                    self.sock = None


def bounded(call, *args):
    if "v2" not in connections:
        return call(*args)  # Local SQLite or guarded disposable test settings.
    if not _JOURNAL_SLOTS.acquire(blocking=False):
        raise DatabaseError("journal busy")
    result = Future()
    handle = _JournalSocket()
    deadline = monotonic() + _JOURNAL_SECONDS

    def invoke():
        try:
            _local.deadline = deadline
            _local.handle = handle
            _check_deadline()
            result.set_result(call(*args))
        except Exception as exc:
            result.set_exception(exc)
        finally:
            try:
                connections["v2"].close()
            finally:
                handle.close()
                _JOURNAL_SLOTS.release()

    try:
        Thread(target=invoke, daemon=True, name="v2-journal").start()
    except RuntimeError as exc:
        _JOURNAL_SLOTS.release()
        raise DatabaseError("journal unavailable") from exc
    try:
        return result.result(timeout=max(0, deadline - monotonic()))
    except TimeoutError as exc:
        handle.close(interrupt=True)
        raise DatabaseError("journal deadline reached") from exc


def _journal():
    db = connections["v2" if "v2" in connections else "default"]
    if hasattr(_local, "handle"):
        _local.handle.attach(db)
    return db


def target():
    try:
        stream = str(UUID(settings.V2_STREAM_ID))
    except ValueError:
        raise DatabaseError("Missing V2 stream") from None
    if not settings.V2_ACCOUNT_REF.strip():
        raise DatabaseError("Missing V2 account")
    return stream, settings.V2_ACCOUNT_REF


def _key(owner, operation):
    return f"{owner}:{operation}"


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _payload(account, owner, operation, identity, intent, now, watermark):
    """Wire 0.0.1 Request._payload and canonical_body, then revision fields."""
    def stamp(value):
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    clock = stamp(now)
    context = {
        "clock": clock, "economic_watermark": watermark,
        "versions": {"config": VERSION, "model": None, "prompt": None},
        "observations": [], "finding_ids": [], "missing_inputs": ["market", "positions"],
        "positions": [], "policy_version": "manual-v1",
    }
    requested = intent.copy()
    if identity != TRADER:
        supplied = requested.pop("context", None)
        context.update(policy_version="agent-v1", clock_source="trader" if supplied else "journal")
        if supplied:
            context.update(supplied)
            if supplied["observations"]:
                context["missing_inputs"] = ["positions"]
        requested.setdefault("reason", "External Trader " + intent["operation"])
        if intent["operation"] == "SELL":
            requested.update(inventory_scope="TRADING", intent="DISCRETIONARY")
    requested.update(
        created_at=clock, expires_at=stamp(now + timedelta(seconds=TTL)),
        decision_watermark=watermark, max_state_lag=0,
        max_observation_age_seconds=TTL, context=context,
    )
    body = {
        "account_ref": account, "trader_id": identity, "trader_version": VERSION,
        "submission_key": _key(owner, operation), "requested": requested,
    }
    digest = hashlib.sha256(_json(body).encode()).hexdigest()
    client_id = "V2" + base64.b32encode(UUID(operation).bytes).decode().rstrip("=")
    return dict(body, status="PENDING", client_order_id=client_id, error_code=None,
                error_details=None, normalized=None, admission=None, outcome=None,
                accounting_summary=None, observed_execution=None), digest


def current(owner):
    """The last published intent survives logout, including terminal results."""
    stream, account = target()
    with _journal().cursor() as cur:
        cur.execute("""
            SELECT operation_id FROM v2.messages
            WHERE stream_id=%s AND account_ref=%s AND trader_id=%s
              AND type='BuyRequest' AND revision=1
              AND submission_key=%s || operation_id::text
            ORDER BY seq DESC LIMIT 1
        """, [stream, account, TRADER, f"{owner}:"])
        row = cur.fetchone()
    if not row:
        return None
    result = lookup(owner, row[0])
    if not result:
        raise DatabaseError("Missing BUY revision")
    return result


def next_operation(owner, previous):
    """One possible successor per terminal intent, even on different devices."""
    if previous and previous["status"] not in ("SUCCESS", "FAIL"):
        return None
    stream, account = target()
    predecessor = previous["request_id"] if previous else None
    return str(uuid5(UUID(stream), _json([account, TRADER, str(owner), predecessor])))


def _execution(data):
    """Expose only venue facts, including partial evidence without declaring a fill final."""
    if not data:
        return None
    facts = {k: data[k] for k in (
        "symbol", "order_id", "exchange", "complete", "exchange_status", "execution_kind", "evidence_hash",
        "executed_base_quantity", "executed_quote_quantity", "fees",
        "executed_at_start", "executed_at_end", "fill_conflict", "omitted_fill_count",
    ) if k in data}
    facts["fills"] = [
        {k: fill[k] for k in ("trade_id", "base_quantity", "quote_quantity",
                               "commission_asset", "commission_quantity") if k in fill}
        for fill in data.get("fills", [])
    ]
    return facts


def lookup(owner, operation, identity=TRADER):
    stream, account = target()
    with _journal().cursor() as cur:
        cur.execute("""
            SELECT message_id, revision, client_order_id, payload::text, seq
            FROM v2.messages
            WHERE stream_id=%s AND account_ref=%s AND type IN ('BuyRequest','SellRequest')
              AND operation_id=%s AND revision IS NOT NULL
              AND trader_id=%s AND submission_key=%s
            ORDER BY revision DESC LIMIT 1
        """, [stream, account, operation, identity, _key(owner, operation)])
        row = cur.fetchone()
        if not row:
            return None
        message, revision, client_id, raw, seq = row
        payload = json.loads(raw)
        requested = payload["requested"]
        outcome = _execution(payload["outcome"])
        observed = _execution(payload["observed_execution"])
        admission = payload["admission"] or {}
        details = payload["error_details"] or admission.get("error_details") or {}
        result = {
            "published": True, "request_id": str(operation), "operation_id": str(operation),
            "message_id": str(message), "revision": revision, "client_order_id": client_id,
            "trader_id": identity, "requested": requested, "operation": requested["operation"],
            "symbol": requested["symbol"], "quote_budget": requested.get("quote_budget"),
            "planned_to_sell": requested.get("planned_to_sell"),
            "expires_at": requested["expires_at"], "status": payload["status"],
            "error_code": payload["error_code"], "reason": details.get("reason"),
            "wait_reason": admission.get("wait_reason"),
            "applied_control_version": admission.get("applied_control_version"),
            "order_id": (outcome or {}).get("order_id") or (observed or {}).get("order_id"),
            "seq": seq, "observed_execution": observed,
            "outcome": outcome, "accounting_summary": payload["accounting_summary"],
        }
        if payload["status"] == "SUCCESS":
            cur.execute("""
                SELECT payload->>'reason', payload->>'asset', payload->>'quantity_delta',
                       payload->>'lot_id', message_id, seq, split_index
                FROM v2.messages WHERE stream_id=%s AND parent_message_id=%s
                  AND type='LotMovement' ORDER BY split_index
            """, [stream, message])
            result["movements"] = [
                dict(reason=reason, asset=asset, delta=delta, lot_id=lot,
                     message_id=str(child) if child else None, seq=child_seq, split_index=index)
                for reason, asset, delta, lot, child, child_seq, index in cur.fetchall()
            ]
        return result


def publish(owner, operation, symbol, budget):
    intent = dict(operation="BUY", symbol=symbol, quote_budget=budget, reason="Confirmed manual PWA BUY")
    return _publish(owner, operation, TRADER, intent)


def publish_agent(identity, key, intent):
    stream, account = target()
    operation = str(uuid5(UUID(stream), _json([account, identity, key])))
    return _publish("agent", operation, identity, intent)


def _publish(owner, operation, identity, intent):
    """MessageStore.enqueue's revision-one transaction on Django's psycopg2 connection."""
    def replay():
        existing = lookup(owner, operation, identity)
        if existing:
            saved = existing["requested"]
            if identity == TRADER:
                if (saved["symbol"], saved["quote_budget"]) != (intent["symbol"], intent["quote_budget"]):
                    raise Conflict
            else:
                # Compare at the original decision cut, never at the current journal tip.
                expected, _ = _payload(account, owner, operation, identity, intent,
                                       datetime.fromisoformat(saved["created_at"]), saved["decision_watermark"])
                if saved != expected["requested"]:
                    raise Conflict
        return existing

    stream, account = target()
    connection = _journal()
    with transaction.atomic(using=connection.alias), connection.cursor() as cur:
        # PostgreSQL 16 bounds each statement and the gaps between them.
        # PostgreSQL 17 adds a native whole-transaction server deadline.
        if connection.pg_version >= 170000:
            cur.execute("SET LOCAL transaction_timeout = '10s'")
        cur.execute("SET LOCAL idle_in_transaction_session_timeout = '4s'")
        cur.execute("SET LOCAL statement_timeout = '5s'")
        cur.execute("SET LOCAL lock_timeout = '2s'")
        if existing := replay():
            return existing
        # JournalView.economic_count. Take the decision snapshot before locking
        # the counter so history reads cannot stall settlement. Worker checks lag.
        cur.execute("""
            SELECT statement_timestamp(), count(*) FROM v2.messages
            WHERE stream_id=%s AND (
                (type IN ('BuyRequest','SellRequest') AND payload->>'status'='SUCCESS')
                OR (type='Reconciliation' AND payload->>'kind'='CORRECTION'))
        """, [stream])
        now, watermark = cur.fetchone()
        cur.execute("""
            SELECT next_seq, accounting_rules_version FROM v2.streams
            WHERE stream_id=%s AND account_ref=%s FOR UPDATE
        """, [stream, account])
        row = cur.fetchone()
        if not row or row[0] <= 1 or row[1] not in ("0.0.1", "0.0.2"):
            raise DatabaseError("Unopened or incompatible stream")
        seq, rules = row
        # A competing retry may have committed while we waited for the lock.
        if existing := replay():
            return existing

        # Serialise against different IDs as well as retries of the same ID.
        if identity == TRADER:
            if operation != next_operation(owner, current(owner)):
                raise Conflict
        else:
            # One outstanding operation per agent. All new keys pass this gate
            # under the stream lock, so only the last publication can be open.
            cur.execute("""
                SELECT latest.payload->>'status'
                FROM v2.messages latest
                WHERE latest.stream_id=%s AND latest.revision IS NOT NULL
                  AND latest.operation_id=(
                      SELECT operation_id FROM v2.messages
                      WHERE stream_id=%s AND account_ref=%s AND trader_id=%s AND revision=1
                      ORDER BY seq DESC LIMIT 1
                  )
                ORDER BY latest.revision DESC LIMIT 1
            """, [stream, stream, account, identity])
            prior = cur.fetchone()
            if prior and prior[0] not in ("SUCCESS", "FAIL"):
                raise Unresolved

        _check_deadline()
        payload, digest = _payload(account, owner, operation, identity, intent, now, watermark)
        cur.execute("""
            INSERT INTO v2.messages
              (stream_id, account_ref, message_id, seq, type, contract_version,
               accounting_rules_version, recorded_at, operation_id, revision, payload,
               body_hash, trader_id, submission_key, client_order_id)
            VALUES (%s,%s,%s,%s,%s,'0.0.1',%s,%s,%s,1,%s::jsonb,%s,%s,%s,%s)
        """, [stream, account, str(uuid4()), seq, intent["operation"].title() + "Request",
              rules, now, operation, _json(payload), digest, identity,
              payload["submission_key"], payload["client_order_id"]])
        cur.execute("UPDATE v2.streams SET next_seq=next_seq+1 WHERE stream_id=%s", [stream])
        if cur.rowcount != 1:
            raise DatabaseError("Stream update failed")
        result = lookup(owner, operation, identity)
        if result is None:
            raise DatabaseError("Missing publication")
        _check_deadline()
        return result
