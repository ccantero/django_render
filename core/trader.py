"""Publish external Trader requests and read their V2 journal evidence."""

import base64
import hashlib
import json
import socket
from concurrent.futures import Future
from math import ceil
from threading import BoundedSemaphore, Lock, Thread, local
from time import monotonic
from datetime import UTC, timedelta
from uuid import UUID, uuid4, uuid5

from django.conf import settings
from django.db import DatabaseError, connections, transaction

TRADER = "pwa-test-trader"
VERSION = "1"
TTL = 60
AGENT_KEY_PREFIX = "agent:"
_PUBLICATIONS_PER_MINUTE = 8
_OUTSTANDING_PUBLICATIONS = 16
_PUBLICATION_WINDOW = timedelta(minutes=1)
_MAX_PUBLICATION_TAIL = 256


class JournalBusy(DatabaseError):
    """A bounded call could not acquire its local slot."""


class Conflict(Exception):
    pass


class PortfolioUnavailable(Exception):
    pass


class PublicationBackpressure(Exception):
    def __init__(self, reason, retry_after):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = retry_after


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
    return bounded_read_or_write("v2", _JOURNAL_SLOTS, _JOURNAL_SECONDS, call, *args)


def bounded_read_or_write(alias, slots, seconds, call, *args):
    if not slots.acquire(blocking=False):
        raise JournalBusy("journal busy")
    result = Future()
    handle = _JournalSocket()
    deadline = monotonic() + seconds

    def invoke():
        error = None
        try:
            _local.deadline = deadline
            _local.handle = handle
            _check_deadline()
            value = call(*args)
        except Exception as exc:
            error = exc
        finally:
            try:
                connections[alias].close()
            finally:
                handle.close()
                slots.release()
                if error is None:
                    result.set_result(value)
                else:
                    result.set_exception(error)

    try:
        Thread(target=invoke, daemon=True, name=alias).start()
    except RuntimeError as exc:
        slots.release()
        raise DatabaseError("journal unavailable") from exc
    try:
        return result.result(timeout=max(0, deadline - monotonic()))
    except TimeoutError as exc:
        handle.close(interrupt=True)
        raise DatabaseError("journal deadline reached") from exc


def _journal():
    return bounded_connection("v2" if "v2" in connections else "default")


def bounded_connection(alias):
    db = connections[alias]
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


def _stamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _payload(account, owner, operation, symbol, budget, now, watermark):
    return _manual_payload(account, owner, operation, dict(symbol=symbol, quote_budget=budget), now, watermark)


def _manual_payload(account, owner, operation, intention, now, watermark):
    sell = "planned_to_sell" in intention
    side = {"operation": "SELL", "inventory_scope": "TRADING", "intent": "DISCRETIONARY"} if sell else {
        "operation": "BUY",
    }
    clock = _stamp(now)
    context = {
        "clock": clock, "economic_watermark": watermark,
        "versions": {"config": VERSION, "model": None, "prompt": None},
        "observations": [], "finding_ids": [], "missing_inputs": ["market", "positions"],
        "positions": [], "policy_version": "manual-v1",
    }
    requested = {
        **side, **intention,
        "created_at": clock, "expires_at": _stamp(now + timedelta(seconds=TTL)),
        "decision_watermark": watermark, "max_state_lag": 0,
        "max_observation_age_seconds": TTL, "context": context,
        "reason": "Confirmed manual PWA SELL" if sell else "Confirmed manual PWA BUY",
    }
    return _wire_payload(account, TRADER, operation, _key(owner, operation), requested)


def _agent_payload(account, trader_id, operation, key, intention, now, watermark):
    clock = _stamp(now)
    context = intention["context"]
    if context is None:
        # V2 requires a clock. This is the journal's receipt time, with no claimed observation.
        context = {
            "clock": clock, "economic_watermark": watermark, "receipt_only": True,
            "versions": {"config": None, "model": None, "prompt": None},
            "observations": [], "finding_ids": [], "positions": [],
            "missing_inputs": ["decision_context"], "policy_version": "agent-http-v1",
        }
    requested = dict(
        intention, context=context, created_at=clock, expires_at=_stamp(now + timedelta(seconds=TTL)),
        decision_watermark=context["economic_watermark"], max_state_lag=0, max_observation_age_seconds=TTL,
    )
    return _wire_payload(account, trader_id, operation, key, requested)


def _wire_payload(account, trader_id, operation, key, requested):
    """V2 Request.canonical_body followed by the revision fields."""
    body = {
        "account_ref": account, "trader_id": trader_id, "trader_version": VERSION,
        "submission_key": key, "requested": requested,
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
              AND type IN ('BuyRequest','SellRequest') AND revision=1
              AND submission_key=%s || operation_id::text
            ORDER BY seq DESC LIMIT 1
        """, [stream, account, TRADER, f"{owner}:"])
        row = cur.fetchone()
    if not row:
        return None
    result = lookup(owner, row[0])
    if not result:
        raise DatabaseError("Missing Trader revision")
    return result


_RECENT_OPERATIONS_SQL = """
            WITH tail AS MATERIALIZED (
                SELECT seq, type, trader_id, account_ref, revision,
                       CASE WHEN type IN ('BuyRequest', 'SellRequest') THEN payload END AS payload
                FROM v2.messages WHERE stream_id=%s ORDER BY seq DESC LIMIT 512
            ), recent AS (
                SELECT seq, type, trader_id, payload->'requested'->>'symbol' AS symbol,
                       payload->'requested'->>'reason' AS reason,
                       payload->'outcome'->>'executed_at_end' AS executed_at,
                       payload->'outcome'->>'executed_quote_quantity' AS executed,
                       payload->'accounting_summary'->>'allocated_cost_usdt' AS allocated,
                       payload->'accounting_summary'->>'realized_pnl_usdt' AS pnl,
                       payload->'accounting_summary'->>'cost_status' AS cost_status,
                       payload->'accounting_summary'->>'fee_cost_status' AS fee_status,
                       payload->'outcome'->>'execution_kind' AS execution_kind
                FROM tail
                WHERE account_ref=%s AND type IN ('BuyRequest', 'SellRequest')
                  AND revision IS NOT NULL AND payload->>'status'='SUCCESS'
                ORDER BY seq DESC LIMIT 10
            )
            SELECT type, trader_id, symbol, reason, executed_at, executed, allocated,
                   pnl, cost_status, fee_status, execution_kind, coverage.tail_capped
            FROM (SELECT count(*)=512 AS tail_capped FROM tail) coverage
            LEFT JOIN recent ON true ORDER BY recent.seq DESC NULLS LAST
        """


def recent_operations():
    """Staff-only settlement read, bounded by the indexed journal tail."""
    stream, account = target()
    with _journal().cursor() as cur:
        cur.execute(_RECENT_OPERATIONS_SQL, [stream, account])
        records = cur.fetchall()
        rows = [row[:-1] for row in records if row[0] is not None]
        return rows, bool(records and records[0][-1] and len(rows) < 10)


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
        "symbol", "order_id", "exchange_status", "execution_kind", "evidence_hash",
        "executed_base_quantity", "executed_quote_quantity", "fees",
        "executed_at_start", "executed_at_end", "fill_conflict", "omitted_fill_count",
    ) if k in data}
    facts["fills"] = [
        {k: fill[k] for k in ("trade_id", "base_quantity", "quote_quantity",
                               "commission_asset", "commission_quantity") if k in fill}
        for fill in data.get("fills", [])
    ]
    return facts


def lookup(owner, operation):
    return _lookup(TRADER, _key(owner, operation), operation)


def lookup_agent(trader_id, operation):
    return _lookup(trader_id, AGENT_KEY_PREFIX + str(operation), operation, agent=True)


def _lookup(trader_id, key, operation, *, agent=False):
    stream, account = target()
    with _journal().cursor() as cur:
        cur.execute("""
            SELECT m.message_id, m.revision, m.client_order_id, m.payload::text, m.seq,
                   m.type, original.message_id, original.seq
            FROM v2.messages m JOIN v2.messages original ON original.stream_id=m.stream_id
                AND original.operation_id=m.operation_id AND original.revision=1
            WHERE m.stream_id=%s AND m.account_ref=%s AND m.operation_id=%s
              AND m.revision IS NOT NULL AND m.trader_id=%s AND m.submission_key=%s
              AND m.type IN ('BuyRequest','SellRequest')
            ORDER BY m.revision DESC LIMIT 1
        """, [stream, account, operation, trader_id, key])
        row = cur.fetchone()
        if not row:
            return None
        message, revision, client_id, raw, seq, kind, initial_message, initial_seq = row
        payload = json.loads(raw)
        requested = payload["requested"]
        outcome = _execution(payload["outcome"])
        observed = _execution(payload["observed_execution"])
        admission = payload["admission"] or {}
        details = payload["error_details"] or admission.get("error_details") or {}
        result = {
            "published": True, "request_id": str(operation), "operation_id": str(operation),
            "message_id": str(message), "revision": revision, "client_order_id": client_id,
            "symbol": requested["symbol"],
            "expires_at": requested["expires_at"], "status": payload["status"],
            "error_code": payload["error_code"], "reason": details.get("reason"),
            "wait_reason": admission.get("wait_reason"),
            "applied_control_version": admission.get("applied_control_version"),
            "order_id": (outcome or {}).get("order_id") or (observed or {}).get("order_id"),
            "seq": seq, "observed_execution": observed,
            "outcome": outcome, "accounting_summary": payload["accounting_summary"],
        }
        if agent:
            result.update(
                trader_id=trader_id, trader_version=payload["trader_version"],
                stream_id=stream, account_ref=account, type=kind, requested=requested,
                publication=dict(message_id=str(initial_message), seq=initial_seq,
                                 recorded_at=requested["created_at"]),
                movements=[],
            )
        elif kind == "BuyRequest":
            result["quote_budget"] = requested["quote_budget"]
        else:
            result.update(operation="SELL", planned_to_sell=requested["planned_to_sell"])
        if payload["status"] == "SUCCESS":
            cur.execute("""
                SELECT payload->>'reason', payload->>'asset', payload->>'quantity_delta',
                       payload->>'lot_id', message_id, seq, split_index,
                       payload->>'cost_delta_usdt', payload->>'cost_status'
                FROM v2.messages WHERE stream_id=%s AND parent_message_id=%s
                  AND type='LotMovement' ORDER BY split_index
            """, [stream, message])
            rows = cur.fetchall()
            if agent and len(rows) != result["accounting_summary"]["child_count"]:
                raise DatabaseError("Incomplete settlement group")
            movements = []
            for reason, asset, delta, lot, mid, child_seq, split, cost, cost_status in rows:
                movement = dict(reason=reason, asset=asset, delta=delta, lot_id=lot)
                if agent:
                    movement.update(message_id=str(mid), seq=child_seq, split_index=split,
                                    cost_delta_usdt=cost, cost_status=cost_status)
                movements.append(movement)
            result["movements"] = movements
        return result


def publish(owner, operation, symbol, budget):
    return _publish(owner, operation, {"symbol": symbol, "quote_budget": budget})


def publish_sell(owner, operation, symbol, quantity):
    return _publish(owner, operation, {"symbol": symbol, "planned_to_sell": quantity})


def publish_agent(trader_id, idempotency_key, intention):
    stream, account = target()
    operation = str(uuid5(UUID(stream), _json([account, trader_id, idempotency_key])))
    return _publish(trader_id, operation, intention, agent=True)


def _publication_snapshot(cur, stream, account):
    # The stream tip and budget evidence must come from the same committed snapshot.
    # History can grow, so read it before locking the stream counter.
    cur.execute("""
        WITH external AS MATERIALIZED (
            SELECT m.operation_id, m.recorded_at FROM v2.messages m
            WHERE m.stream_id=%s AND m.account_ref=%s AND m.revision=1
              AND m.trader_id LIKE %s AND m.submission_key=%s || m.operation_id::text
        )
        SELECT s.next_seq,
            (SELECT count(*) FROM external e WHERE NOT EXISTS (
                SELECT 1 FROM v2.messages terminal
                WHERE terminal.stream_id=s.stream_id AND terminal.operation_id=e.operation_id
                  AND terminal.revision > 1 AND terminal.payload->>'status' IN ('SUCCESS','FAIL')
            )),
            ARRAY(SELECT recorded_at FROM external ORDER BY recorded_at DESC LIMIT %s)
        FROM v2.streams s WHERE s.stream_id=%s AND s.account_ref=%s
    """, [stream, account, AGENT_KEY_PREFIX + "%", AGENT_KEY_PREFIX,
          _PUBLICATIONS_PER_MINUTE, stream, account])
    snapshot = cur.fetchone()
    if snapshot is None:
        raise DatabaseError("Missing publication stream")
    return snapshot


def _check_publication_budget(cur, stream, account, snapshot, next_seq):
    snapshot_seq, outstanding, published_at = snapshot
    if not 0 <= next_seq - snapshot_seq <= _MAX_PUBLICATION_TAIL:
        raise DatabaseError("Publication snapshot exceeded journal tail bound")

    # The worker preserves the original Trader and submission key on each revision.
    # Only a terminal revision releases outstanding capacity. The sequence range
    # is bounded and uses the existing (stream_id, seq) index.
    cur.execute("""
        SELECT statement_timestamp(),
            count(*) FILTER (WHERE m.revision=1)
                - count(*) FILTER (WHERE m.revision > 1 AND m.payload->>'status' IN ('SUCCESS','FAIL')),
            array_agg(m.recorded_at) FILTER (WHERE m.revision=1)
        FROM v2.messages m
        WHERE m.stream_id=%s AND m.account_ref=%s AND m.seq >= %s AND m.seq < %s
          AND m.trader_id LIKE %s AND m.submission_key=%s || m.operation_id::text
    """, [stream, account, snapshot_seq, next_seq, AGENT_KEY_PREFIX + "%", AGENT_KEY_PREFIX])
    now, outstanding_change, new_publications = cur.fetchone()
    outstanding += outstanding_change
    if outstanding < 0:
        raise DatabaseError("Inconsistent publication backlog")
    if outstanding >= _OUTSTANDING_PUBLICATIONS:
        raise PublicationBackpressure("outstanding_limit", 15)

    recent = sorted(when for when in published_at + (new_publications or []) if when > now - _PUBLICATION_WINDOW)
    if len(recent) >= _PUBLICATIONS_PER_MINUTE:
        available_at = recent[-_PUBLICATIONS_PER_MINUTE] + _PUBLICATION_WINDOW
        raise PublicationBackpressure("rate_limit", ceil((available_at - now).total_seconds()))
    return now


def _publish(owner, operation, intention, *, agent=False):
    """MessageStore.enqueue's revision-one transaction on Django's psycopg connection."""
    trader_id, key = (owner, AGENT_KEY_PREFIX + operation) if agent else (TRADER, _key(owner, operation))

    def replay():
        existing = _lookup(trader_id, key, operation, agent=agent)
        if existing is None:
            return None
        if agent:
            saved = dict(existing["requested"])
            for name in ("created_at", "expires_at", "decision_watermark", "max_state_lag", "max_observation_age_seconds"):
                del saved[name]
            if saved["context"].get("receipt_only") is True:
                saved["context"] = None
        else:
            saved = {name: existing[name] for name in ("symbol", "quote_budget", "planned_to_sell")
                     if name in existing}
        if _json(saved) != _json(intention):
            raise Conflict
        return existing

    stream, account = target()
    connection = _journal()
    require_portfolio = not agent and "planned_to_sell" in intention
    if require_portfolio:
        from core import trader_portfolio

        # A retry already accepted by the journal needs no portfolio evidence.
        # Keep the independent reader outside the writer transaction.
        if existing := replay():
            return existing
        if trader_portfolio.read()["status"] not in ("AVAILABLE", "DEGRADED"):
            if existing := replay():
                return existing
            raise PortfolioUnavailable

    with transaction.atomic(using=connection.alias), connection.cursor() as cur:
        # PostgreSQL 16 bounds each statement and the gaps between them.
        # PostgreSQL 17 adds a native whole-transaction server deadline.
        if connection.pg_version >= 170000:
            cur.execute("SET LOCAL transaction_timeout = '10s'")
        cur.execute("SET LOCAL idle_in_transaction_session_timeout = '4s'")
        cur.execute("SET LOCAL statement_timeout = '5s'")
        cur.execute("SET LOCAL lock_timeout = '2s'")
        if not require_portfolio and (existing := replay()):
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
        snapshot = _publication_snapshot(cur, stream, account) if agent else None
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

        if agent:
            now = _check_publication_budget(cur, stream, account, snapshot, seq)
        elif operation != next_operation(owner, current(owner)):
            raise Conflict

        _check_deadline()
        if agent:
            payload, digest = _agent_payload(account, trader_id, operation, key, intention, now, watermark)
        else:
            payload, digest = _manual_payload(account, owner, operation, intention, now, watermark)
        kind = "BuyRequest" if payload["requested"]["operation"] == "BUY" else "SellRequest"
        cur.execute("""
            INSERT INTO v2.messages
              (stream_id, account_ref, message_id, seq, type, contract_version,
               accounting_rules_version, recorded_at, operation_id, revision, payload,
               body_hash, trader_id, submission_key, client_order_id)
            VALUES (%s,%s,%s,%s,%s,'0.0.1',%s,%s,%s,1,%s::jsonb,%s,%s,%s,%s)
        """, [stream, account, str(uuid4()), seq, kind, rules, now, operation, _json(payload),
              digest, trader_id, key, payload["client_order_id"]])
        cur.execute("UPDATE v2.streams SET next_seq=next_seq+1 WHERE stream_id=%s", [stream])
        if cur.rowcount != 1:
            raise DatabaseError("Stream update failed")
        result = _lookup(trader_id, key, operation, agent=agent)
        if result is None:
            raise DatabaseError("Missing publication")
        _check_deadline()
        return result
