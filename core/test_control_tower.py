import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core import control_tower, trader_views


def evidence(now, **values):
    return dict(version=1, run_id='test-run', started_at=(now-timedelta(minutes=20)).isoformat(),
                at=now.isoformat(), state='running', max_age=120, **values)


@pytest.fixture
def sample():
    now = timezone.now()
    global_control = dict(state='RUN', version=123)
    worker = evidence(now, cycle=1, control=global_control | {'observed_at': now.isoformat()},
                      requests={}, economic_count=0, settling=False,
                      account=dict(at=now.isoformat(), state='verified'))
    producer = evidence(now, interval=60, internal='ON:test:', cycles={
        'BUY': dict(at=now.isoformat(), number=4, outcome='FULL_SLOTS'),
        'SELL': dict(at=now.isoformat(), number=4, outcome='NO_EXIT_SIGNAL', trading='NO_EXIT_SIGNAL'),
    }, trading=True)
    return dict(now=now, worker=worker, producer=producer, desired_global=global_control,
                desired_internal=('ON:test:', now-timedelta(minutes=10)),
                db_health='ok', journal_health='ok', publisher_ready=True,
                credentials='enabled', portfolio={'status': 'AVAILABLE', 'publication': {'published_at': now}})


@pytest.mark.parametrize(('outcome', 'reason'), [
    ('FULL_SLOTS', 'Full Slots'),
    ('INSUFFICIENT_FUNDS', 'Insufficient Funds'),
    ('NO_CANDIDATES', 'No Candidates'),
])
def test_buy_evaluation_can_be_healthy_without_a_trade(sample, outcome, reason):
    sample['producer']['cycles']['BUY']['outcome'] = outcome
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'] == ('green', reason)


def test_old_cycle_cannot_be_hidden_by_full_slots_or_old_success(sample):
    sample['producer']['cycles']['BUY']['at'] = (sample['now']-timedelta(minutes=10)).isoformat()
    sample['worker']['requests']['internal_buy'] = {'success': (
        sample['now']-timedelta(days=5)).isoformat()}
    row = control_tower.evaluate(**sample)['Internal BUY']
    assert row['working'] == ('red', 'Cycle Missing')
    assert row['activity'][-1][0] == 'Last BUY'


def test_internal_off_and_publication_unavailability_are_distinct(sample):
    sample['desired_internal'] = ('OFF:test:', sample['now'])
    sample['producer']['internal'] = 'OFF:test:'
    sample['publisher_ready'] = False
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'] == ('grey', 'Disabled')
    assert rows['External SELL']['working'][0] == 'red'


def test_idle_external_request_health_and_missing_worker_evidence(sample):
    rows = control_tower.evaluate(**sample)
    assert rows['External SELL']['working'] == ('green', 'Ready for requests')
    sample['worker'] = None
    assert control_tower.evaluate(**sample)['External SELL']['working'][0] == 'yellow'


def test_unresolved_execution_overrides_healthy_buy_cycle(sample):
    sample['worker']['requests']['internal_buy'] = {'issue': 'unresolved'}
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('red', 'Unresolved Execution')


@pytest.mark.django_db
def test_view_staff_get_refresh_and_no_cache(client, django_user_model, monkeypatch, sample):
    route = reverse('control_tower')
    assert client.get(route).status_code == 302
    user = django_user_model.objects.create_user('staff', is_staff=False)
    client.force_login(user)
    assert client.get(route).status_code == 403
    user.is_staff = True
    user.save()
    monkeypatch.setattr(control_tower, 'collect', lambda: control_tower.evaluate(**sample))
    response = client.get(route)
    assert response.status_code == 200
    assert 'no-store' in response.headers['Cache-Control']
    assert b'data-refresh-seconds="30"' in response.content
    assert b'/static/core/js/control_tower.js' in response.content
    assert b'http-equiv="refresh"' not in response.content
    assert b'Full Slots' in response.content and b'Trader Portfolio API' in response.content
    assert client.post(route).status_code == 405


@pytest.mark.django_db
@pytest.mark.parametrize(('user_fields', 'visible'), [
    (None, False),
    ({}, False),
    ({'is_staff': True}, True),
    ({'is_superuser': True}, True),
], ids=['anonymous', 'member', 'staff', 'superuser'])
def test_portfolio_link_in_shared_operator_menu(client, django_user_model, user_fields, visible):
    if user_fields is not None:
        client.force_login(django_user_model.objects.create_user('operator', **user_fields))

    page = client.get(reverse('home'))
    assert page.status_code == 200
    navbar = page.content.split(b'id="navbar-menu"', 1)[1].split(b'</nav>', 1)[0]
    portfolio = f'<a class="nav-link" href="{reverse("trader_buy")}">Portafolio V2</a>'.encode()
    tower = f'<a class="nav-link" href="{reverse("control_tower")}">Control Tower</a>'.encode()
    assert (tower in navbar) is visible
    assert (portfolio in navbar) is visible
    assert f'href="{reverse("dashboard_demo")}"'.encode() in navbar
    assert f'href="{reverse("currencyconverter:calculadora")}"'.encode() in navbar
    assert (f'href="{reverse("dust_dashboard")}"'.encode() in navbar) is (user_fields is not None)


@pytest.mark.django_db
@pytest.mark.parametrize('role', ['is_staff', 'is_superuser'])
def test_trading_pwa_links_to_control_tower_and_back(client, django_user_model, monkeypatch, sample, role, settings):
    monkeypatch.setattr(trader_views.trader_portfolio, 'read', lambda: {'capital': {'journal_usdt': '100'}})
    settings.V2_STREAM_ID = '00000000-0000-0000-0000-000000000001'
    settings.V2_ACCOUNT_REF = 'fixture'
    monkeypatch.setattr(trader_views.trader, 'bounded', lambda *args: None)
    monkeypatch.setattr(control_tower, 'collect', lambda: control_tower.evaluate(**sample))
    user = django_user_model.objects.create_user('operator', **{role: True})
    client.force_login(user)
    trading = reverse('trader_buy')
    tower = reverse('control_tower')

    trading_page = client.get(trading)
    assert trading_page.status_code == 200
    assert f'href="{tower}" lang="en">Control Tower</a>'.encode() in trading_page.content

    tower_page = client.get(tower)
    assert tower_page.status_code == 200
    assert f'href="{trading}"'.encode() in tower_page.content

    internal_page = client.get(reverse('internal_buy'))
    assert internal_page.status_code == 200
    expected_links = {trading.encode(), tower.encode()}
    for page in (trading_page, tower_page, internal_page):
        navbar = page.content.split(b"id='navbar'", 1)[1].split(b'</nav>', 1)[0]
        assert set(re.findall(rb'<a class="nav-link" href="([^"]+)"', navbar)) == expected_links
        assert f'href="{trading}">Trading V2</a>'.encode() in navbar
        assert f'action="{reverse("logout")}"'.encode() in navbar
        assert f'href="{reverse("dashboard")}'.encode() not in page.content

    assert b'Patrimonio total, PnL realizado y PnL no realizado' not in trading_page.content


@pytest.mark.django_db
def test_tower_rows_disclose_status_and_existing_execution_evidence(client, django_user_model, monkeypatch, sample):
    now = sample['now']
    sample['worker']['requests']['internal_buy'] = {'success': now.isoformat()}
    sample['desired_internal'] = ('OFF:test:', now)
    monkeypatch.setattr(control_tower, 'collect', lambda: control_tower.evaluate(**sample))
    client.force_login(django_user_model.objects.create_user('staff', is_staff=True))

    page = client.get(reverse('control_tower')).content.decode()
    assert page.count('<details ') == len(control_tower.evaluate(**sample)) == 12
    buy_row = page.split('id="internal-buy">', 1)[1].split('</details>', 1)[0]
    summary, evidence = buy_row.split('</summary>', 1)
    assert 'Enabled' in summary and 'Working' in summary
    assert 'Last cycle' in evidence and 'Last BUY' in evidence
    assert f'{now:%H:%M:%S} UTC' in evidence


def test_control_acknowledgement_and_pause_leave_sell_ready(sample):
    sample['desired_global'] = dict(state='PAUSE', version=124)
    rows = control_tower.evaluate(**sample)
    assert rows['Global BUY control']['enabled'] == ('grey', 'Paused')
    assert rows['Global BUY control']['working'][0] == 'yellow'
    assert rows['External SELL']['working'] == ('green', 'Ready for requests')
    sample['worker']['control'] = sample['desired_global'] | {'observed_at': sample['now'].isoformat()}
    rows = control_tower.evaluate(**sample)
    assert rows['Global BUY control']['working'] == ('green', 'Worker verified PAUSE')
    assert rows['Internal BUY']['working'] == ('grey', 'Global BUY paused')
    assert rows['External BUY']['working'] == ('grey', 'Global BUY paused')


def test_stale_turn_with_live_producer_and_stale_producer_are_distinct(sample):
    sample['producer']['cycles']['BUY']['at'] = (sample['now']-timedelta(minutes=10)).isoformat()
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('red', 'Cycle Missing')
    sample['producer']['at'] = (sample['now']-timedelta(minutes=10)).isoformat()
    assert control_tower.evaluate(**sample)['Internal BUY']['working'][0] == 'yellow'
    sample['worker']['peer_at'] = sample['producer']['at']
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('red', 'Strategy producer progress stopped')
    sample['worker']['at'] = sample['producer']['at']
    assert control_tower.evaluate(**sample)['Binance Bot V2 runtime']['working'][0] == 'yellow'


def test_inventory_comparison_is_invalidated_by_settlement_and_time(sample):
    inventory = dict(at=sample['now'].isoformat(), state='matched', economic_count=0)
    sample['producer']['inventory'] = inventory
    assert control_tower.evaluate(**sample)['Inventory reconciliation']['working'][0] == 'green'
    inventory['state'] = 'mismatch'
    assert control_tower.evaluate(**sample)['Inventory reconciliation']['working'][0] == 'red'
    sample['worker']['economic_count'] = 1
    assert control_tower.evaluate(**sample)['Inventory reconciliation']['working'][0] == 'yellow'
    sample['worker']['economic_count'] = 0
    inventory['at'] = (sample['now']-timedelta(minutes=10)).isoformat()
    assert control_tower.evaluate(**sample)['Inventory reconciliation']['working'][0] == 'yellow'


def test_portfolio_uses_read_model_and_venue_failure_surfaces(sample):
    sample['worker']['account']['state'] = 'failed'
    sample['portfolio'] = {'status': 'DEGRADED', 'reason': 'partial_or_stale_evidence'}
    rows = control_tower.evaluate(**sample)
    assert rows['Binance API connectivity']['working'][0] == 'red'
    assert rows['Internal BUY']['working'][0] == 'red'
    assert rows['External SELL']['working'][0] == 'red'
    assert rows['Trader Portfolio API']['working'] == ('green', 'API available. Portfolio data partial or stale')


@pytest.mark.parametrize(('result', 'expected'), [
    ({'status': 'DEGRADED', 'operational': {'status': 'PARTIAL', 'snapshot': {'valuation_status': 'PARTIAL'}}},
     ('green', 'API available. Valuation partial')),
    ({'status': 'DEGRADED', 'operational': {'status': 'PARTIAL', 'snapshot': {'valuation_status': 'UNAVAILABLE'}}},
     ('green', 'API available. Valuation unavailable')),
    ({'status': 'DEGRADED', 'operational': {'status': 'PARTIAL'}},
     ('green', 'API available. Portfolio data partial or stale')),
    ({'status': 'UNAVAILABLE', 'reason': 'no_snapshot'},
     ('yellow', 'Portfolio publication missing')),
    ({'status': 'UNAVAILABLE', 'reason': 'accounting_observation_expired'},
     ('yellow', 'Portfolio accounting evidence stale')),
    ({'status': 'UNAVAILABLE', 'reason': 'publication_unverified'},
     ('red', 'Portfolio publication did not verify')),
    ({'status': 'UNAVAILABLE', 'reason': 'portfolio_database_unavailable'},
     ('red', 'Portfolio database read failed')),
    ({'status': 'UNAVAILABLE', 'reason': 'portfolio_reader_busy'},
     ('yellow', 'Portfolio reader busy')),
])
def test_portfolio_api_availability_and_data_quality(sample, result, expected):
    sample['portfolio'] = result
    assert control_tower.evaluate(**sample)['Trader Portfolio API']['working'] == expected


def test_no_recent_signed_spot_check_does_not_require_an_idle_agent_to_trade(sample):
    sample['worker']['account']['at'] = (sample['now']-timedelta(minutes=10)).isoformat()
    rows = control_tower.evaluate(**sample)
    assert rows['Binance API connectivity']['working'][0] == 'yellow'
    assert rows['External BUY']['working'] == ('green', 'Ready for requests')
    assert rows['External SELL']['working'] == ('green', 'Ready for requests')
    sample['worker']['requests']['external_sell'] = {'expires': (sample['now']-timedelta(minutes=5)).isoformat()}
    assert control_tower.evaluate(**sample)['External SELL']['working'] == ('red', 'Request overdue')



def test_execution_only_updates_working_when_it_matches_the_current_cycle(sample):
    cycle = sample['producer']['cycles']['BUY']
    cycle.update(outcome='PUBLISHED', operation='current')
    entry = {'success': (sample['now'] - timedelta(days=2)).isoformat(), 'success_operation': 'historical'}
    sample['worker']['requests']['internal_buy'] = entry
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('green', 'Evaluation published a request')
    entry.update(success=sample['now'].isoformat(), success_operation='current')
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('green', 'BUY Executed')


@pytest.mark.parametrize('gate', ['internal', 'global'])
def test_trading_sell_remains_healthy_while_buy_disable_is_acknowledged(sample, gate):
    now = sample['now']
    if gate == 'internal':
        sample['desired_internal'] = ('OFF:new:', now)
    else:
        sample['desired_global'] = dict(state='PAUSE', version=124)

    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['enabled'][0] == 'grey'
    assert rows['Internal BUY']['working'][0] == 'yellow'
    assert rows['TRADING strategy']['working'] == ('green', 'No Exit Triggered')

    if gate == 'internal':
        sample['producer']['internal'] = 'OFF:new:'
    else:
        sample['worker']['control'] = sample['desired_global'] | {'observed_at': now.isoformat()}
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'][0] == 'grey'
    assert rows['TRADING strategy']['working'] == ('green', 'No Exit Triggered')


def test_trading_buy_resume_requires_current_acknowledgement_and_cycle(sample):
    now = sample['now']
    sample['desired_global'] = dict(state='RUN', version=125)
    sample['worker']['control'] = dict(state='PAUSE', version=124, observed_at=now.isoformat())
    sample['desired_internal'] = ('ON:new:', now)
    sample['producer']['internal'] = 'OFF:old:'
    sample['producer']['cycles']['BUY']['at'] = (now - timedelta(seconds=10)).isoformat()
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'][0] == 'yellow'

    sample['worker']['control'] = sample['desired_global'] | {'observed_at': now.isoformat()}
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'][0] == 'yellow'
    sample['producer']['internal'] = 'ON:new:'
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == ('yellow', 'Internal BUY: Awaiting evaluation cycle')

    sample['producer']['cycles']['BUY'].update(at=now.isoformat(), outcome='EXECUTION_ERROR')
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == ('red', 'Internal BUY: Execution Error')


@pytest.mark.parametrize('buy_gate', ['on', 'off', 'paused'])
@pytest.mark.parametrize(('failure', 'reason'), [
    ('exit', 'TRADING SELL: Execution Error'),
    ('worker', 'Worker failed'),
    ('venue', 'Signed Spot account check failed'),
])
def test_trading_keeps_exit_and_shared_failures_visible(sample, buy_gate, failure, reason):
    if buy_gate == 'off':
        sample['desired_internal'] = ('OFF:new:', sample['now'])
    elif buy_gate == 'paused':
        sample['desired_global'] = dict(state='PAUSE', version=124)
    if failure == 'exit':
        sample['producer']['cycles']['SELL']['trading'] = 'EXECUTION_ERROR'
    elif failure == 'worker':
        sample['worker']['state'] = 'failed'
    else:
        sample['worker']['account']['state'] = 'failed'
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == ('red', reason)


@pytest.mark.parametrize('side', ['BUY', 'SELL'])
def test_trading_with_an_active_side_unverified_is_yellow(sample, side):
    if side == 'SELL':
        sample['desired_internal'] = ('OFF:new:', sample['now'])
        sample['producer']['cycles']['SELL']['trading'] = 'INCOMPLETE'
    else:
        sample['producer']['cycles']['BUY']['outcome'] = 'INCOMPLETE'
    capability = 'TRADING SELL' if side == 'SELL' else 'Internal BUY'
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == (
        'yellow', f'{capability}: Evaluation evidence incomplete',
    )


def test_trading_reports_failed_buy_ahead_of_incomplete_exit(sample):
    sample['producer']['cycles']['SELL']['trading'] = 'INCOMPLETE'
    sample['worker']['requests']['internal_buy'] = {'issue': 'unresolved'}
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == (
        'red', 'Internal BUY: Unresolved Execution',
    )


def test_trading_reports_sell_turn_failure_even_after_scope_evaluated(sample):
    sample['producer']['cycles']['SELL']['outcome'] = 'EXECUTION_ERROR'
    assert control_tower.evaluate(**sample)['TRADING strategy']['working'] == (
        'red', 'TRADING SELL: Execution Error',
    )


def test_global_buy_resume_requires_a_new_cycle_with_internal_buy_continuously_on(sample):
    now = sample['now']
    resumed = now - timedelta(seconds=5)
    version = (resumed - control_tower.EPOCH) // timedelta(microseconds=1)
    sample['desired_global'] = dict(state='RUN', version=version)
    sample['worker']['control'] = dict(state='PAUSE', version=version - 1, observed_at=now.isoformat())
    cycle = sample['producer']['cycles']['BUY']
    cycle['at'] = (resumed - timedelta(seconds=25)).isoformat()
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'][0] == 'yellow'

    sample['worker']['control'] = sample['desired_global'] | {'observed_at': now.isoformat()}
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'] == ('yellow', 'Awaiting evaluation cycle')
    assert rows['TRADING strategy']['working'] == ('yellow', 'Internal BUY: Awaiting evaluation cycle')

    cycle['at'] = now.isoformat()
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'] == ('green', 'Full Slots')
    assert rows['TRADING strategy']['working'][0] == 'green'

    cycle['outcome'] = 'EXECUTION_ERROR'
    rows = control_tower.evaluate(**sample)
    assert rows['Internal BUY']['working'] == ('red', 'Execution Error')
    assert rows['TRADING strategy']['working'][0] == 'red'


@pytest.mark.parametrize(('gate', 'lane', 'expected_row'), [
    ('internal', 'internal_buy', 'Internal BUY'),
    ('global', 'internal_buy', 'Internal BUY'),
    ('global', 'external_buy', 'External BUY'),
    ('credentials', 'external_buy', 'External BUY'),
    ('credentials', 'external_sell', 'External SELL'),
])
@pytest.mark.parametrize('execution', ['unknown', 'overdue submission'])
def test_disabled_admission_keeps_existing_unresolved_execution_visible(
    sample, gate, lane, expected_row, execution,
):
    now = sample['now']
    if gate == 'internal':
        sample['desired_internal'] = ('OFF:new:', now)
        sample['producer']['internal'] = 'OFF:new:'
    elif gate == 'global':
        sample['desired_global'] = dict(state='PAUSE', version=124)
        sample['worker']['control'] = sample['desired_global'] | {'observed_at': now.isoformat()}
    else:
        sample['credentials'] = 'disabled'
    entry = {'issue': 'unresolved'} if execution == 'unknown' else {
        'submitting': (now - timedelta(minutes=5)).isoformat(),
    }
    sample['worker']['requests'][lane] = entry

    rows = control_tower.evaluate(**sample)
    assert rows[expected_row]['enabled'][0] == 'grey'
    assert rows[expected_row]['working'] == ('red', 'Unresolved Execution')
    assert rows['TRADING strategy']['working'] == ('green', 'No Exit Triggered')

    sample['worker']['requests'][lane] = {
        'at': now.isoformat(),
        'success': now.isoformat(),
        'expires': (now - timedelta(minutes=5)).isoformat(),  # An ordinary pending request.
    }
    rows = control_tower.evaluate(**sample)
    assert rows[expected_row]['enabled'][0] == 'grey'
    assert rows[expected_row]['working'][0] == 'grey'
    assert rows['TRADING strategy']['working'] == ('green', 'No Exit Triggered')
