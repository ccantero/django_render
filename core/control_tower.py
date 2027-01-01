"""Read-only operational evidence for the staff Control Tower."""

import json
from datetime import UTC, datetime, timedelta
from threading import BoundedSemaphore

from django.conf import settings
from django.db import DatabaseError, connection, connections
from django.utils import timezone

from core import trader, trader_agent, trader_portfolio
from core.models import AppSetting, BotControl
from core.trader_views import _internal_state


_JOURNAL_SLOT = BoundedSemaphore(1)
# Two normal observation writes and the runtime's 45-second venue work window.
HEARTBEAT = 120
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
TURN_REASONS = {
    'FULL_SLOTS': 'Full Slots',
    'INSUFFICIENT_FUNDS': 'Insufficient Funds',
    'NO_CANDIDATES': 'No Candidates',
    'NO_ELIGIBLE_CANDIDATE': 'No Candidates',
    'CANDIDATES_PREFILTERED': 'No Eligible Candidates',
    'NO_PROPOSAL': 'No actionable BUY proposal',
    'NO_EXIT_SIGNAL': 'No Exit Triggered',
    'NO_TRADEABLE_EXIT': 'Exit constrained by venue filters',
    'PUBLISHED': 'Evaluation published a request',
}

# The same column-scoped access required by the external submit and status paths.
PUBLICATION_COLUMNS = (
    'stream_id account_ref message_id seq type contract_version accounting_rules_version '
    'recorded_at operation_id revision payload body_hash trader_id submission_key client_order_id'
).split()
READ_COLUMNS = (
    'stream_id account_ref message_id seq type recorded_at operation_id revision payload '
    'trader_id submission_key client_order_id parent_message_id split_index'
).split()


def _read_journal(stream, account, check_publication):
    db = trader.bounded_connection('v2')
    with db.cursor() as cur:
        cur.execute('SELECT current_database()')
        if not stream:
            return 'ok', None, {}
        publisher = None
        if check_publication:
            try:
                cur.execute("""
                    SELECT s.next_seq > 1 AND s.accounting_rules_version IN ('0.0.1', '0.0.2')
                      AND current_setting('transaction_read_only') = 'off'
                      AND has_column_privilege('v2.streams', 'next_seq', 'UPDATE')
                      AND (SELECT bool_and(has_column_privilege('v2.messages', col, 'INSERT'))
                           FROM unnest(%s::text[]) AS c(col))
                      AND (SELECT bool_and(has_column_privilege('v2.messages', col, 'SELECT'))
                           FROM unnest(%s::text[]) AS c(col))
                      AND EXISTS (SELECT 1 FROM pg_catalog.pg_trigger
                                  WHERE tgrelid = 'v2.messages'::regclass
                                    AND tgname = 'pin_message_rules' AND tgenabled IN ('O', 'A'))
                    FROM v2.streams s WHERE s.stream_id = %s AND s.account_ref = %s
                """, [PUBLICATION_COLUMNS, READ_COLUMNS, stream, account])
                row = cur.fetchone()
                publisher = bool(row and row[0])
            except DatabaseError:
                publisher = False
        try:
            cur.execute("""
                SELECT o.lane, o.evidence::text
                FROM v2.operational_status o JOIN v2.streams s USING (stream_id)
                WHERE o.stream_id = %s AND s.account_ref = %s
            """, [stream, account])
            samples = {lane: json.loads(raw) for lane, raw in cur.fetchall()}
        except DatabaseError:
            samples = {}  # Includes compatible rollout against the previous bot schema.
    return 'ok', publisher, samples


def collect():
    try:
        stream, account = trader.target()
    except DatabaseError:
        stream = account = None

    desired = internal = None
    try:
        control = BotControl.get_solo()
        setting = AppSetting.objects.filter(key='v2.internal_buy.' + stream).first() if stream else None
        if control:
            desired = dict(state='PAUSE' if control.is_paused else 'RUN',
                           version=(control.updated_at - EPOCH) // timedelta(microseconds=1))
        if setting and _internal_state(setting.value):
            internal = setting.value, setting.updated_at
        django_db = 'ok' if connection.vendor == 'postgresql' else 'not_postgres'
    except DatabaseError:
        django_db = 'failed'

    credentials = trader_agent.credential_status()
    journal_db, publisher, samples = 'unconfigured', None, {}
    if 'v2' in connections:
        try:
            journal_db, publisher, samples = trader.bounded_read_or_write(
                'v2', _JOURNAL_SLOT, 6, _read_journal, stream, account, credentials == 'enabled',
            )
        except trader.JournalBusy:
            journal_db = 'busy'
        except DatabaseError:
            journal_db = 'failed'

    portfolio = trader_portfolio.read(report_busy=True) if credentials == 'enabled' else {}
    return evaluate(timezone.now(), samples.get('worker'), samples.get('producer'),
                    desired, internal, django_db, journal_db, publisher, credentials, portfolio)


def _stamp(value):
    try:
        stamp = value if isinstance(value, datetime) else datetime.fromisoformat(value)
        return stamp if stamp.utcoffset() is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _fresh(value, now, seconds):
    stamp = _stamp(value)
    return stamp is not None and timedelta(0) <= now - stamp <= timedelta(seconds=seconds)


def _number(value, minimum, maximum):
    return type(value) is int and minimum <= value <= maximum


def _sample(raw, now):
    raw = _object(raw)
    at, start = _stamp(raw.get('at')), _stamp(raw.get('started_at'))
    if (not _number(raw.get('version'), 1, 1) or not isinstance(raw.get('run_id'), str)
            or not at or not start or not start <= at <= now
            or raw.get('state') not in ('running', 'failed', 'stopped')
            or not _number(raw.get('max_age'), 60, 300)):
        return {}
    return raw


def _object(value):
    return value if isinstance(value, dict) else {}


def _row(working, *, enabled=None, activity=()):
    return dict(working=working, enabled=enabled, activity=[
        (label, _stamp(at), number) for label, at, number in activity
    ])


def _runtime_lane(sample, peer, now, name):
    if not sample:
        return 'yellow', f'{name} evidence unavailable'
    if not _fresh(sample['at'], now, HEARTBEAT):
        if peer and _fresh(peer.get('at'), now, HEARTBEAT) and peer['run_id'] == sample['run_id']:
            peer_observation = _stamp(peer.get('peer_at'))
            if (peer_observation and _stamp(sample['started_at']) <= peer_observation <= _stamp(peer['at'])
                    and _stamp(peer['at']) - peer_observation > timedelta(seconds=HEARTBEAT)):
                return 'red', f'{name} progress stopped'
        return 'yellow', f'{name} evidence stale'
    if sample['state'] != 'running':
        return 'red', f'{name} {sample["state"]}'
    return 'green', f'{name} progressing'


def _combined(*statuses, reason):
    return next((status for color in ('red', 'yellow') for status in statuses if status[0] == color),
                ('green', reason))


def _latest(samples, key):
    observations = []
    for sample in samples:
        item = _object(sample.get(key))
        at = _stamp(item.get('at'))
        if at and at <= _stamp(sample['at']):
            observations.append(item | {'max_age': sample['max_age']})
    return max(observations, key=lambda item: _stamp(item['at']), default={})


def _request_issue(entry, now, fresh_worker, *, execution_only=False):
    if not fresh_worker:
        return None
    submitting = _stamp(entry.get('submitting'))
    if entry.get('issue') == 'unresolved' or (submitting and now - submitting > timedelta(seconds=HEARTBEAT)):
        return 'red', 'Unresolved Execution'
    if execution_only:
        return None
    expires = _stamp(entry.get('expires'))
    if expires and now - expires > timedelta(seconds=HEARTBEAT):
        return 'red', 'Request overdue'
    if entry.get('terminal_error') is True and _fresh(entry.get('at'), now, HEARTBEAT):
        return 'red', 'Execution Error'
    return None


def _turn(cycle, producer, health, worker_health, now, *, changed=None, trading=False):
    if health[0] != 'green':
        return health
    if worker_health[0] != 'green':
        return worker_health
    # Each side has its own configured cadence. Allow for publication and shared venue work.
    interval = producer.get('interval')
    if type(interval) is not int or interval < 1:
        return 'yellow', 'Cycle cadence unverified'
    at = _stamp(cycle.get('at'))
    started = _stamp(producer['started_at'])
    deadline_from = max(started, changed) if changed else started
    if at and deadline_from <= at <= _stamp(producer['at']):
        deadline_from = at
    else:
        at = None
    if (now - deadline_from).total_seconds() > interval + HEARTBEAT:
        return 'red', 'Cycle Missing'
    if at is None:
        return 'yellow', 'Awaiting evaluation cycle'
    outcome = cycle.get('trading' if trading else 'outcome')
    if outcome == 'EXECUTION_ERROR' or cycle.get('outcome') == 'EXECUTION_ERROR':
        return 'red', 'Execution Error'
    if isinstance(outcome, str) and outcome in TURN_REASONS:
        return 'green', TURN_REASONS[outcome]
    return 'yellow', 'Evaluation evidence incomplete'


def _portfolio(result, credentials):
    if credentials == 'disabled':
        return ('grey', 'Trader credentials disabled'), ('grey', 'Disabled')
    if credentials == 'invalid':
        return ('red', 'Trader credential configuration invalid'), ('red', 'API authorization unavailable')
    reason = result.get('reason')
    if not isinstance(reason, str):
        reason = None
    if reason == 'portfolio_disabled':
        return ('grey', 'Portfolio reader disabled'), ('grey', 'Disabled')
    enabled = 'green', 'OK'
    status = result.get('status')
    if status == 'AVAILABLE':
        return enabled, ('green', 'Verified current portfolio response')
    if status == 'DEGRADED':
        operational = _object(result.get('operational'))
        if operational.get('status') == 'PARTIAL':
            valuation = _object(operational.get('snapshot')).get('valuation_status')
            if valuation == 'PARTIAL':
                return enabled, ('green', 'API available. Valuation partial')
            if valuation == 'UNAVAILABLE':
                return enabled, ('green', 'API available. Valuation unavailable')
        return enabled, ('green', 'API available. Portfolio data partial or stale')
    if reason == 'portfolio_reader_busy':
        return enabled, ('yellow', 'Portfolio reader busy')
    failure = {
        'portfolio_database_unavailable': 'Portfolio database read failed',
        'portfolio_reader_unconfigured': 'Portfolio reader configuration invalid',
        'portfolio_reader_unavailable': 'Pinned portfolio reader unavailable',
        'portfolio_target_unconfigured': 'Portfolio target unconfigured',
        'publication_unverified': 'Portfolio publication did not verify',
    }
    if reason in failure:
        return enabled, ('red', failure[reason])
    unavailable = {
        'no_snapshot': 'Portfolio publication missing',
        'accounting_observation_expired': 'Portfolio accounting evidence stale',
        'verified_current_publication_required': 'Current portfolio data unavailable',
    }
    return enabled, ('yellow', unavailable.get(reason, 'Portfolio availability unverified'))


def _limiting_side(name, status, shared):
    color, reason = status
    if color in ('red', 'yellow') and status not in shared:
        return color, f'{name}: {reason}'
    return status


def evaluate(now, worker, producer, desired_global, desired_internal,
             db_health, journal_health, publisher_ready, credentials, portfolio):
    worker, producer = _sample(worker, now), _sample(producer, now)
    # A restarted runtime cannot inherit the other lane's previous invocation.
    if worker and producer and worker['run_id'] != producer['run_id']:
        if _stamp(worker['started_at']) >= _stamp(producer['started_at']):
            producer = {}
        else:
            worker = {}
    wh = _runtime_lane(worker, producer, now, 'Worker')
    ph = _runtime_lane(producer, worker, now, 'Strategy producer')
    if wh[0] == 'green' and worker.get('contiguous') is False:
        wh = 'red', 'Worker detected a journal sequence gap'
    live_worker = wh[0] == 'green' and _number(worker.get('cycle'), 1, 2**63 - 1)
    if wh[0] == 'green' and not live_worker:
        wh = 'yellow', 'No completed Worker cycle'
    database = ('green', 'Django and journal reads succeeded')
    if db_health == 'failed' or journal_health == 'failed':
        database = 'red', 'Django database read failed' if db_health == 'failed' else 'V2 journal connection failed'
    elif db_health != 'ok' or journal_health != 'ok':
        database = 'yellow', 'PostgreSQL checks incomplete'

    samples = [sample for sample in (worker, producer) if sample]
    account = _latest(samples, 'account')
    inventory = _latest(samples, 'inventory')
    suspended = live_worker and (worker.get('suspended') is True or (
        _stamp(worker.get('api_not_before')) and _stamp(worker['api_not_before']) > now
    ))
    venue = 'yellow', 'Recent signed Spot evidence unavailable'
    if suspended:
        venue = 'red', 'Binance API suspended'
    elif account and _fresh(account['at'], now, account['max_age']):
        if account.get('state') == 'verified':
            venue = 'green', 'Signed Spot account verified'
        elif account.get('state') == 'failed':
            venue = 'red', 'Signed Spot account check failed'

    inventory_health = 'yellow', 'Current Binance and journal comparison unavailable'
    if (live_worker and worker.get('settling') is False and inventory
            and _fresh(inventory['at'], now, inventory['max_age'])
            and _number(inventory.get('economic_count'), 0, 2**63 - 1)
            and inventory['economic_count'] == worker.get('economic_count')):
        if inventory.get('state') == 'matched':
            inventory_health = 'green', 'Spot quantities match the journal'
        elif inventory.get('state') == 'mismatch':
            inventory_health = 'red', 'Spot inventory differs from the journal'

    persisted_paused = desired_global and desired_global['state'] == 'PAUSE'
    global_enabled = (('grey', 'Paused') if persisted_paused else ('green', 'OK')) if desired_global else (
        'yellow', 'Desired state unavailable')
    seen = _object(worker.get('control'))
    global_ack = (live_worker and desired_global and _fresh(seen.get('observed_at'), now, HEARTBEAT)
                  and all(seen.get(k) == v for k, v in desired_global.items()))
    if global_ack:
        global_working = 'green', 'Worker verified PAUSE' if persisted_paused else 'Worker verified RUN'
    elif wh[0] == 'red':
        global_working = wh
    else:
        global_working = 'yellow', 'Worker has not verified current BUY control'

    rows = {
        'Binance Bot V2 runtime': _row(_combined(wh, ph, reason='Worker and strategy producer progressing'),
                                      activity=[('Worker progress', worker.get('at'), None),
                                                ('Producer progress', producer.get('at'), None)]),
        'Django application': _row(('green', 'Authenticated operational page rendered')),
        'PostgreSQL connectivity': _row(database),
        'Binance API connectivity': _row(venue, activity=[('Last signed check', account.get('at'), None)]),
        'Inventory reconciliation': _row(inventory_health, activity=[('Last observation', inventory.get('at'), None)]),
        'Global BUY control': _row(global_working, enabled=global_enabled,
                                   activity=[('Worker observation', seen.get('observed_at'), None)]),
    }
    requests = _object(worker.get('requests'))
    cycles = _object(producer.get('cycles'))
    armed = desired_internal and desired_internal[0].startswith('ON:')
    internal_off = desired_internal and not armed
    buy_disabled = persisted_paused or internal_off
    internal_ack = ph[0] == 'green' and desired_internal and producer.get('internal') == desired_internal[0]
    buy_cycle, sell_cycle = _object(cycles.get('BUY')), _object(cycles.get('SELL'))
    buy, sell = _object(requests.get('internal_buy')), _object(requests.get('internal_sell'))
    buy_issue = _request_issue(buy, now, live_worker, execution_only=buy_disabled)
    sell_issue = _request_issue(sell, now, live_worker)

    buy_enabled = (('green', 'OK') if armed else ('grey', 'Disabled')) if desired_internal else (
        'yellow', 'Internal BUY setting unavailable')
    paused_ack = persisted_paused and global_ack
    if persisted_paused and not internal_off:
        buy_enabled = 'grey', 'Global BUY paused'
    if buy_issue:
        buy_working = buy_issue
    elif paused_ack or (internal_off and internal_ack):
        buy_working = 'grey', 'Global BUY paused' if paused_ack else 'Disabled'
    elif not (internal_ack and global_ack and armed):
        buy_working = _combined(wh, ph, global_working, ('yellow', 'Internal BUY state unverified'), reason='')
    elif venue[0] == 'red':
        buy_working = venue
    else:
        global_changed = EPOCH + timedelta(microseconds=desired_global['version'])
        changed = max(desired_internal[1], global_changed)
        buy_working = _turn(buy_cycle, producer, ph, wh, now, changed=changed)
    sell_working = sell_issue or (venue if venue[0] == 'red' else _turn(sell_cycle, producer, ph, wh, now))
    for name, side, cycle, entry, enabled, status in (
        ('Internal BUY', 'BUY', buy_cycle, buy, buy_enabled, buy_working),
        ('Internal SELL', 'SELL', sell_cycle, sell, ('green', 'OK') if producer else ('yellow', 'Runtime policy unverified'), sell_working),
    ):
        if (status == ('green', TURN_REASONS['PUBLISHED']) and cycle.get('operation')
                and cycle['operation'] == entry.get('success_operation')):
            status = 'green', side + ' Executed'
        rows[name] = _row(status, enabled=enabled, activity=[
            ('Last cycle', cycle.get('at'), cycle.get('number') if _number(cycle.get('number'), 1, 2**63 - 1) else None),
            ('Last ' + side, entry.get('success'), None),
        ])

    for side in ('BUY', 'SELL'):
        entry = _object(requests.get('external_' + side.lower()))
        buy_paused = side == 'BUY' and persisted_paused
        issue = _request_issue(entry, now, live_worker, execution_only=credentials == 'disabled' or buy_paused)
        if credentials == 'disabled':
            enabled = 'grey', 'Trader credentials disabled'
            working = issue or enabled
        elif credentials == 'invalid':
            enabled = working = 'red', 'Trader credential configuration invalid'
        elif buy_paused:
            enabled = 'grey', 'Global BUY paused'
            working = issue or (enabled if global_ack else global_working)
        else:
            enabled = 'green', 'OK'
            if not publisher_ready and (publisher_ready is False or journal_health == 'failed'):
                working = 'red', 'Trader journal publication unavailable'
            elif not publisher_ready:
                working = 'yellow', 'Trader publication readiness unverified'
            elif issue:
                working = issue
            elif wh[0] != 'green':
                working = wh
            elif side == 'BUY' and not global_ack:
                working = global_working
            elif venue[0] == 'red':
                working = venue
            else:
                working = 'green', 'Ready for requests'
        rows['External ' + side] = _row(working, enabled=enabled, activity=[
            ('Last terminal request', entry.get('at'), None), ('Last ' + side, entry.get('success'), None),
        ])

    enabled, working = _portfolio(portfolio, credentials)
    rows['Trader Portfolio API'] = _row(working, enabled=enabled, activity=[
        ('Last verified publication', _object(portfolio.get('publication')).get('published_at'), None),
    ])
    if producer.get('trading') is True:
        enabled = 'green', 'OK'
        exit_working = sell_issue or (venue if venue[0] == 'red' else _turn(sell_cycle, producer, ph, wh, now, trading=True))
        shared = wh, ph, venue
        exit_working = _limiting_side('TRADING SELL', exit_working, shared)
        working = exit_working if buy_disabled else _combined(
            exit_working, _limiting_side('Internal BUY', buy_working, shared), reason=exit_working[1])
    else:
        enabled, working = ('yellow', 'Runtime policy unverified'), _combined(
            wh, ph, ('yellow', 'TRADING strategy unverified'), reason='')
    rows['TRADING strategy'] = _row(working, enabled=enabled, activity=[('Last exit cycle', sell_cycle.get('at'), None)])
    return rows
