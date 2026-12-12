"""The user-facing run: clock, start date, and model setup."""

import csv
from datetime import datetime, timedelta

import pytest
import simpy

from health_service_sim.generator import Generator
from health_service_sim.process import Process
from health_service_sim.resources import BaseResource
from health_service_sim.runner import Setup, run


class Slide:
    def __init__(self, id, arrival_time, **props):
        self.id = id
        self.arrival_time = arrival_time


def test_run_uses_the_start_date_and_records_exits(tmp_path, capsys):
    start = datetime(2026, 1, 5, 9, 0)

    def setup(env, start):
        bench = BaseResource(env, capacity=1, name="bench")
        screen = Process(
            env,
            "screen",
            [bench],
            {"distribution": "constant", "params": {"mean": 0}},
        )
        arrivals = Generator(
            env,
            "slides",
            Slide,
            first_stage=screen,
            working_days=[0, 1, 2, 3, 4],
            working_hours=(9, 16),
            arrival_params={"distribution": "constant", "params": {"rate": 2}},
            simulation_start_datetime=start,
        )
        return Setup(processes=[screen], resources=[bench], generators=[arrivals])

    results = run(
        start,
        until=timedelta(hours=7) + start,
        random_seed=3,
        setup=setup,
        output_dir=tmp_path,
    )

    assert results.at(0) == start
    assert results.until == start + timedelta(hours=7)
    assert results.seed == 3
    assert [item["exit_time"] for item in results.exited] == [0, 210]
    assert results.exited[0]["exit_at"] == start
    assert results.exited[1]["exit_at"] == datetime(2026, 1, 5, 12, 30)
    assert results.exited[0]["length_of_stay"] == 0
    with results.files[0].open(newline="") as output:
        assert list(csv.reader(output)) == [
            ["entity_id", "process", "entry", "exit"],
            ["1", "screen", "05/01/2026 09:00:00", "05/01/2026 09:00:00"],
            ["2", "screen", "05/01/2026 12:30:00", "05/01/2026 12:30:00"],
        ]
    with results.files[1].open(newline="") as output:
        assert list(csv.reader(output)) == [
            ["resource", "capacity", "amount", "granted", "released"],
            ["bench", "1.0", "1.0", "05/01/2026 09:00:00", "05/01/2026 09:00:00"],
            ["bench", "1.0", "1.0", "05/01/2026 12:30:00", "05/01/2026 12:30:00"],
        ]
    assert results.kpis["utilisation"]["bench"]["utilisation"] == 0.0
    printed = capsys.readouterr().out
    assert "Simulation started at 05/01/2026 09:00:00" in printed
    assert "Entities processed: 2" in printed


def test_csv_records_entry_and_exit_for_every_process(tmp_path):
    start = datetime(2026, 1, 5, 9, 0)

    def setup(env, start):
        report = Process(env, "report", [], {"distribution": "constant", "params": {"mean": 5}})
        screen = Process(
            env,
            "screen",
            [],
            {"distribution": "constant", "params": {"mean": 10}},
            next_process=report,
        )
        arrivals = Generator(
            env,
            "slides",
            Slide,
            first_stage=screen,
            working_days=[0],
            working_hours=(9, 10),
            arrival_params={"distribution": "constant", "params": {"rate": 1}},
            simulation_start_datetime=start,
        )
        return Setup(processes=[screen, report], generators=[arrivals])

    results = run(start, until=30, random_seed=1, setup=setup, output_dir=tmp_path)
    with results.files[0].open(newline="") as output:
        assert list(csv.reader(output)) == [
            ["entity_id", "process", "entry", "exit"],
            ["1", "screen", "05/01/2026 09:00:00", "05/01/2026 09:10:00"],
            ["1", "report", "05/01/2026 09:10:00", "05/01/2026 09:15:00"],
        ]
    one = {"n": 1, "median": 15.0, "q1": 15.0, "q3": 15.0, "iqr": 0.0, "min": 15.0, "max": 15.0}
    assert results.kpis["length_of_stay"] == one
    assert results.kpis["waiting_times"]["screen"]["median"] == 10.0
    assert results.kpis["waiting_times"]["screen"]["min"] == 10.0
    assert results.kpis["waiting_times"]["screen"]["max"] == 10.0
    assert results.kpis["waiting_times"]["report"]["median"] == 5.0
    assert results.kpis["utilisation"] == {}


def test_resource_utilisation_counts_time_the_resource_is_held(tmp_path, capsys):
    start = datetime(2026, 1, 5, 9, 0)

    def setup(env, start):
        bench = BaseResource(env, capacity=1, name="bench")
        screen = Process(
            env,
            "screen",
            [bench],
            {"distribution": "constant", "params": {"mean": 10}},
        )
        arrivals = Generator(
            env,
            "slides",
            Slide,
            first_stage=screen,
            working_days=[0],
            working_hours=(9, 10),
            arrival_params={"distribution": "constant", "params": {"rate": 6}},
            simulation_start_datetime=start,
        )
        return Setup(processes=[screen], resources=[bench], generators=[arrivals])

    results = run(start, until=30, random_seed=1, setup=setup, output_dir=tmp_path)
    bench = results.kpis["utilisation"]["bench"]
    assert bench["busy_minutes"] == 30.0
    assert bench["available_minutes"] == 30.0
    assert bench["utilisation"] == 100.0
    assert "  bench: 100%" in capsys.readouterr().out


def test_run_does_not_treat_the_start_date_as_a_monday(tmp_path):
    # 7 January 2026 is a Wednesday. Monday-only generation stays closed.
    start = datetime(2026, 1, 7, 9, 0)

    def setup(env, start):
        screen = Process(env, "screen", [], {"distribution": "constant", "params": {"mean": 0}})
        arrivals = Generator(
            env,
            "slides",
            Slide,
            first_stage=screen,
            working_days=[0],
            working_hours=(9, 16),
            arrival_params={"distribution": "constant", "params": {"rate": 5}},
            simulation_start_datetime=start,
        )
        return Setup(processes=[screen], generators=[arrivals])

    results = run(start, until=60, random_seed=1, setup=setup, output_dir=tmp_path)
    assert results.exited == []
    assert results.generators[0].entity_count == 0


def test_setup_rejects_an_object_of_the_wrong_kind():
    with pytest.raises(TypeError):
        Setup(processes=["screen"])
    screen = Process(
        simpy.Environment(),
        "screen",
        [],
        {"distribution": "constant", "params": {"mean": 0}},
    )
    with pytest.raises(TypeError):
        Setup(resources=[screen])
    with pytest.raises(TypeError):
        run(
            datetime(2026, 1, 5, 9, 0),
            until=1,
            random_seed=1,
            setup=lambda env, start: [screen],
        )


def test_run_rejects_a_horizon_that_is_not_after_the_start():
    start = datetime(2026, 1, 5, 9, 0)
    with pytest.raises(ValueError):
        run(start, until=start, random_seed=1, setup=lambda env, start: Setup())
