from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core import control_tower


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
    assert control_tower.evaluate(**sample)['Internal BUY']['working'] == ('red', 'Execution Error')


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
    assert b'http-equiv="refresh"' in response.content
    assert b'Full Slots' in response.content and b'Trader Portfolio API' in response.content
    assert client.post(route).status_code == 405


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
    assert rows['Trader Portfolio API']['working'][0] == 'yellow'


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
