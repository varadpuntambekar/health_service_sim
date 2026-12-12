"""Shift availability and float capacity for resources."""

from datetime import datetime, time

import pytest
import simpy

from health_service_sim.resources import (
    BaseResource,
    Equipment,
    HumanResource,
    Schedule,
    TimeSlot,
)

MONDAY = datetime(2026, 1, 5, 9, 0)


def _minutes_between(start: datetime, end: datetime) -> float:
    return (end - start).total_seconds() / 60


def test_time_slot_covers_each_listed_interval_and_an_overnight_tail():
    clinic = TimeSlot(time(9, 0), time(12, 0), days_of_week=[0])
    assert clinic.is_available_at(datetime(2026, 1, 5, 9, 0))
    assert clinic.is_available_at(datetime(2026, 1, 5, 11, 59))
    assert not clinic.is_available_at(datetime(2026, 1, 5, 12, 0))
    assert not clinic.is_available_at(datetime(2026, 1, 6, 10, 0))

    night = TimeSlot(time(22, 0), time(6, 0), days_of_week=[0])
    assert night.is_available_at(datetime(2026, 1, 5, 23, 0))
    assert night.is_available_at(datetime(2026, 1, 6, 2, 0))
    assert not night.is_available_at(datetime(2026, 1, 6, 22, 0))
    assert not night.is_available_at(datetime(2026, 1, 5, 5, 0))


def test_shift_is_open_during_any_of_its_timeslots():
    shift = Schedule("split day")
    shift.add_time_slot(time(9, 0), time(12, 0), days_of_week=[0])
    shift.add_time_slot(time(13, 0), time(16, 0), days_of_week=[0])

    assert shift.is_available_at(datetime(2026, 1, 5, 10, 0))
    assert shift.is_available_at(datetime(2026, 1, 5, 14, 0))
    assert not shift.is_available_at(datetime(2026, 1, 5, 12, 30))
    assert shift.get_next_available_time(datetime(2026, 1, 5, 12, 30)) == datetime(
        2026, 1, 5, 13, 0
    )


def test_float_capacity_grants_in_order_and_records_time():
    env = simpy.Environment()
    resource = BaseResource(env, capacity=2.5, name="bench")
    granted = []

    def use_bench(env):
        first = resource.request(1)
        yield first
        second = resource.request(1)
        yield second
        third = resource.request(1)
        assert not third.triggered
        assert resource.in_use == 2
        yield env.timeout(30)
        resource.release(first)
        yield third
        granted.append((env.now, third.waiting_time, first.holding_time))

    env.process(use_bench(env))
    env.run(until=31)

    assert granted == [(30, 30, 30)]
    assert resource.in_use == 2
    assert resource.request(0.6).triggered is False
    with pytest.raises(ValueError):
        resource.request(2.6)


def test_human_resource_waits_for_the_next_timeslot_in_the_shift():
    # Sunday 10:00. The shift is Monday morning and Monday afternoon only.
    start = datetime(2026, 1, 4, 10, 0)
    shift = Schedule("clinic")
    shift.add_time_slot(time(9, 0), time(12, 0), days_of_week=[0])
    shift.add_time_slot(time(13, 0), time(16, 0), days_of_week=[0])
    env = simpy.Environment()
    nurse = HumanResource(env, 1.0, start, shift, name="nurse")
    morning = []
    afternoon = []

    def request_at(env, at, log):
        yield env.timeout(at)
        usage = nurse.request()
        yield usage
        log.append(env.now)
        nurse.release(usage)

    monday_morning = _minutes_between(start, datetime(2026, 1, 5, 9, 0))
    monday_noon = _minutes_between(start, datetime(2026, 1, 5, 12, 0))
    monday_afternoon = _minutes_between(start, datetime(2026, 1, 5, 13, 0))
    env.process(request_at(env, 0, morning))
    env.process(request_at(env, monday_noon, afternoon))
    env.run(until=monday_afternoon + 1)

    assert morning == [monday_morning]
    assert afternoon == [monday_afternoon]
    assert nurse.simulation_start_datetime == start
    assert len(nurse.schedule.time_slots) == 2


def test_request_during_a_shift_waits_only_for_capacity():
    shift = Schedule("day")
    shift.add_time_slot(time(9, 0), time(17, 0), days_of_week=[0, 1, 2, 3, 4])
    env = simpy.Environment()
    nurse = HumanResource(env, 1.0, MONDAY, shift, name="nurse")
    granted = []

    def work(env):
        first = nurse.request()
        yield first
        second = nurse.request()
        yield env.timeout(20)
        nurse.release(first)
        yield second
        granted.append((env.now, second.waiting_time))

    env.process(work(env))
    env.run(until=21)
    assert granted == [(20, 20)]


def test_release_after_the_shift_does_not_grant_until_the_next_opening():
    start = datetime(2026, 1, 5, 16, 50)
    shift = Schedule("day")
    shift.add_time_slot(time(9, 0), time(17, 0), days_of_week=[0, 1])
    env = simpy.Environment()
    nurse = HumanResource(env, 1.0, start, shift, name="nurse")
    granted = []

    def work(env):
        first = nurse.request()
        yield first
        second = nurse.request()
        yield env.timeout(30)
        nurse.release(first)
        assert not second.triggered
        yield second
        granted.append(env.now)

    env.process(work(env))
    opens_again = _minutes_between(start, datetime(2026, 1, 6, 9, 0))
    env.run(until=opens_again + 1)
    assert granted == [opens_again]


def test_overnight_slot_is_open_after_midnight_and_closed_the_next_evening():
    night = Schedule("night")
    night.add_time_slot(time(22, 0), time(6, 0), days_of_week=[0])

    open_tail = datetime(2026, 1, 6, 2, 0)
    env = simpy.Environment()
    nurse = HumanResource(env, 1.0, open_tail, night, name="night nurse")
    usage = nurse.request()
    assert usage.triggered
    assert usage.waiting_time == 0

    closed = datetime(2026, 1, 6, 7, 0)
    next_open = datetime(2026, 1, 12, 22, 0)
    env = simpy.Environment()
    nurse = HumanResource(env, 1.0, closed, night, name="night nurse")
    granted = []

    def work(env):
        usage = nurse.request()
        yield usage
        granted.append(env.now)

    env.process(work(env))
    opens_again = _minutes_between(closed, next_open)
    env.run(until=opens_again + 1)
    assert granted == [opens_again]


def test_human_resource_rejects_a_shift_with_no_timeslots():
    env = simpy.Environment()
    with pytest.raises(ValueError):
        HumanResource(env, 1.0, MONDAY, Schedule("empty"), name="nurse")


def test_equipment_starts_only_when_a_full_batch_is_waiting():
    env = simpy.Environment()
    stainer = Equipment(env, capacity=1, batch_size=3, name="stainer")
    waiting = [stainer.request() for _ in range(2)]
    assert all(not request.triggered for request in waiting)
    assert stainer.in_use == 0

    third = stainer.request()
    batch = waiting + [third]
    assert all(request.triggered for request in batch)
    assert all(request.granted_at == 0 for request in batch)
    assert stainer.in_use == 1

    leftover = stainer.request()
    assert not leftover.triggered
    stainer.release(waiting[0])
    assert stainer.in_use == 1
    assert not leftover.triggered
    stainer.release(waiting[1])
    stainer.release(third)
    assert stainer.in_use == 0
    assert not leftover.triggered


def test_equipment_capacity_is_how_many_batches_can_run():
    env = simpy.Environment()
    oven = Equipment(env, capacity=2, batch_size=2, name="oven")
    running = [oven.request() for _ in range(4)]
    assert all(request.triggered for request in running)
    assert oven.in_use == 2

    extra = oven.request()
    assert not extra.triggered
    oven.release(running[0])
    oven.release(running[1])
    assert oven.in_use == 1
    assert not extra.triggered

    partner = oven.request()
    assert extra.triggered and partner.triggered
    assert oven.in_use == 2


def test_equipment_defaults_to_a_batch_of_one_and_rejects_bad_sizes():
    env = simpy.Environment()
    centrifuge = Equipment(env, capacity=1, name="centrifuge")
    assert centrifuge.batch_size == 1
    assert centrifuge.capacity == 1
    assert centrifuge.request().triggered

    with pytest.raises(ValueError):
        Equipment(env, capacity=1, batch_size=0)
    with pytest.raises(TypeError):
        Equipment(env, capacity=1.5, batch_size=1)
    with pytest.raises(ValueError):
        centrifuge.request(2)
