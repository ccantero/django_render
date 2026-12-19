"""Optional, staff-only accounting read. No exchange calls or admission decisions."""

import json
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.db import DatabaseError, InterfaceError, OperationalError, transaction

from core import trader
from core.models import BotControl
from core.views import logger
from django_render.version import current_release_info


def log_receipt_error(stage, error):
    cause = error.__cause__ or error
    code = getattr(cause, 'pgcode', None) or getattr(cause, 'sqlstate', None)
    sqlstate = code if isinstance(code, str) and re.fullmatch('[0-9A-Z]{5}', code) else 'unknown'
    reason = 'validation'
    if isinstance(error, DatabaseError):
        # libpq connection startup failures can omit SQLSTATE. Match known
        # phrases for classification only, keeping driver text out of logs.
        detail = str(error).lower()
        if sqlstate.startswith('28') or (sqlstate == 'unknown' and any(phrase in detail for phrase in (
                'authentication failed', 'no password supplied', 'no pg_hba.conf entry'))):
            reason = 'authentication'
        elif sqlstate == '42501' or (sqlstate == 'unknown' and 'permission denied' in detail):
            reason = 'permissions'
        elif isinstance(cause, TimeoutError) or any(phrase in detail for phrase in (
                'timeout expired', 'timed out', 'statement timeout', 'lock timeout', 'journal deadline reached')):
            reason = 'timeout'
        elif sqlstate == '57014':
            reason = 'query_canceled'
        elif sqlstate.startswith('08') or (sqlstate == 'unknown' and (
                isinstance(error, (InterfaceError, OperationalError)) or detail == 'journal socket unavailable')):
            reason = 'connection'
        else:
            reason = 'database'
    logger.warning(
        'V2 receipt evidence unavailable event=v2_evidence_error component=trader_evidence '
        'stage=%s reason=%s sqlstate=%s exception_class=%s app_version=%s '
        'schema_version=unknown data_contract_version=unknown',
        stage, reason, sqlstate, type(error).__name__, current_release_info()['version'],
    )


def desired_state():
    try:
        control = BotControl.get_solo()
    except DatabaseError:
        return None
    return None if control is None else ("PAUSE" if control.is_paused else "RUN")


def balances(symbol, result):
    """Read only on demand. A Worker event dates the evidence, never proves liveness."""
    stream, account = trader.target()
    minimum, lot_id = 1, None
    if result and result["status"] == "SUCCESS":
        lot_id = result["operation_id"]
        minimum = result["seq"] + result["accounting_summary"]["child_count"]
    db = trader._journal()
    try:
        with transaction.atomic(using=db.alias), db.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout = '5s'")
            # One PostgreSQL snapshot. Exclude producer-only publications from
            # activity. Check the latest economic anchor and the actual bytes of
            # the canonical JSON written by projections.save (migration 0004).
            cur.execute("""
                SELECT s.next_seq-1, anchor.seq, activity.recorded_at,
                       market.base, balances->>'USDT', balances->>market.base,
                       lots->%s::text->>'quantity'
                FROM v2.streams s
                JOIN v2.messages opening ON opening.stream_id=s.stream_id
                    AND opening.seq=1 AND opening.type='InitialState'
                CROSS JOIN LATERAL (
                    SELECT item->>'base_asset' AS base
                    FROM jsonb_array_elements(opening.payload->'symbol_catalog'->'markets') item
                    WHERE item->>'symbol'=%s AND item->>'quote_asset'='USDT'
                ) market
                CROSS JOIN LATERAL (
                    SELECT seq, accounting_state_hash FROM v2.messages
                    WHERE stream_id=s.stream_id AND type IN ('InitialState','LotMovement')
                    ORDER BY seq DESC LIMIT 1
                ) anchor
                CROSS JOIN LATERAL (
                    SELECT recorded_at FROM v2.messages
                    WHERE stream_id=s.stream_id AND seq >= s.next_seq-256
                      AND (revision>1 OR (type='Reconciliation' AND payload->>'kind'
                           IN ('DISPATCH_PASS','DISPATCH_PASS_END','BUY_CONTROL','V2_RUNTIME')))
                    ORDER BY seq DESC LIMIT 1
                ) activity
                JOIN v2.projections p ON p.stream_id=s.stream_id
                    AND p.cursor BETWEEN anchor.seq AND s.next_seq-1
                    AND p.state_hash=anchor.accounting_state_hash
                CROSS JOIN LATERAL json_to_record(p.state)
                    AS snapshot(account_ref text, watermark bigint, balances json, lots json)
                WHERE s.stream_id=%s AND s.account_ref=%s
                  AND snapshot.account_ref=s.account_ref AND snapshot.watermark=anchor.seq
                  AND anchor.seq >= %s
                  AND s.next_seq-1=(SELECT max(seq) FROM v2.messages WHERE stream_id=s.stream_id)
                  AND activity.recorded_at BETWEEN statement_timestamp()-interval '60 seconds'
                                               AND statement_timestamp()
                  AND encode(sha256(convert_to(p.state::text,'UTF8')),'hex')=p.state_hash
                LIMIT 2
            """, [lot_id, symbol, stream, account, minimum])
            rows = cur.fetchall()
    except DatabaseError:
        return None
    if len(rows) != 1:
        return None
    tip, anchor, activity, asset, cash, quantity, lot = rows[0]
    if not asset or cash is None:
        return None
    return dict(tip=tip, anchor=anchor, activity=activity, asset=asset, cash=cash, quantity=quantity, lot=lot)


def runtime_receipt(stream, account, request_value):
    """Only the stream tip can prove the reported queue is still current."""
    with trader._journal().cursor() as cur:
        cur.execute("""
            SELECT m.payload::text, m.recorded_at, m.seq, statement_timestamp()
            FROM v2.streams s JOIN v2.messages m
              ON m.stream_id=s.stream_id AND m.account_ref=s.account_ref AND m.seq=s.next_seq-1
            WHERE s.stream_id=%s AND s.account_ref=%s
              AND m.type='Reconciliation' AND m.payload->>'kind'='V2_RUNTIME'
              AND m.payload->>'request'=%s AND m.revision IS NULL
              AND NOT EXISTS (SELECT 1 FROM v2.messages n
                              WHERE n.stream_id=s.stream_id AND n.seq>m.seq)
        """, [stream, account, request_value])
        row = cur.fetchone()
    if row is None:
        return None
    raw, recorded, seq, now = row
    return json.loads(raw), recorded, seq, now


def verified_receipt(row, value, global_buy):
    """Reject stale, incomplete, future or cross-generation operational evidence."""
    def amount(raw):
        return isinstance(raw, str) and Decimal(raw).is_finite()

    try:
        data, recorded, seq, now = row
        if not timedelta(0) <= now - recorded <= timedelta(seconds=60):
            return None
        completed = datetime.fromisoformat(data['completed_at'])
        if completed > recorded or now - completed >= timedelta(seconds=60):
            return None
        if (data['request'] != value or data['version'] != 2 or type(data['version']) is not int
                or data['kind'] != 'V2_RUNTIME'
                or not re.fullmatch('[a-f0-9]{40}', data['release'])
                or data['inventory'] not in ('matched', 'mismatch', 'deferred', None)
                or any(type(data[k]) is not bool for k in ('reviewed', 'blocked', 'suspended'))
                or any(type(data[k]) is not int or data[k] < 0 for k in (
                    'pending_buy_count', 'submitting_or_unknown_buy_count', 'worker_cycle',
                    'unknown_count', 'submitting_count', 'max_positions', 'free_slots', 'unpriced', 'anchor',
                    'positions', 'active_lots'))
                or not 0 < data['anchor'] < seq or not data['worker_cycle']
                or not 0 <= data['free_slots'] <= data['max_positions'] or not data['max_positions']
                or data['submitting_or_unknown_buy_count'] > data['submitting_count'] + data['unknown_count']
                or (data['reviewed'] and (not data['asset'] or not value.endswith(':' + data['asset'] + 'USDT')))
                or not amount(data['commitments']) or Decimal(data['commitments']) < 0
                or not amount(data['journal_usdt'])
                or (data['quantity'] is not None and not amount(data['quantity']))):
            return None
        oldest = completed
        exchange = data.get('exchange')
        if exchange:
            at = datetime.fromisoformat(exchange['at'])
            if (at > recorded or now - at > timedelta(seconds=60)
                    or not amount(exchange['free']) or Decimal(exchange['free']) < 0):
                exchange = None
            else:
                oldest = min(oldest, at)
        global_matches = False
        if global_buy and data['global_state'] in ('PAUSE', 'RUN'):
            updated = global_buy.updated_at
            observed = datetime.fromisoformat(data['global_observed_at'])
            version = (updated - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)
            global_matches = (data['global_version'] == version and updated <= observed <= completed
                              and now - observed <= timedelta(seconds=60)
                              and data['global_state'] == ('PAUSE' if global_buy.is_paused else 'RUN'))
            if global_matches:
                oldest = min(oldest, observed)
        remaining_ms = int((oldest + timedelta(seconds=60) - now).total_seconds() * 1000)
        return dict(data, recorded=recorded, seq=seq, exchange=exchange,
                    global_matches=global_matches, remaining_ms=max(0, remaining_ms))
    except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError) as exc:
        log_receipt_error('validation', exc)
        return None
