"""Optional, staff-only accounting read. No exchange calls or admission decisions."""

from django.db import DatabaseError, transaction

from core import trader
from core.models import BotControl


def desired_state():
    # BotControl.get_solo() can create a row. Evidence reads must not do that.
    try:
        paused = BotControl.objects.filter(pk=1).values_list("is_paused", flat=True).first()
    except DatabaseError:
        return None
    return None if paused is None else ("PAUSE" if paused else "RUN")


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
                           IN ('DISPATCH_PASS','DISPATCH_PASS_END','BUY_CONTROL')))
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
