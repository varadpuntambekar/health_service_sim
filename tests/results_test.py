"""KPIs read back from the entity and resource CSVs."""

import csv
from datetime import datetime

import pytest
import simpy

from health_service_sim.resources import BaseResource, Equipment
from health_service_sim.results import Results


def _results():
    return Results(datetime(2026, 1, 5, 9, 0), 0, 1, [], [], [])


def _write(path, rows):
    lines = ["entity_id,process,entry,exit", *rows]
    path.write_text("\n".join(lines) + "\n")


def test_report_kpis_gives_median_iqr_min_and_max(tmp_path, capsys):
    path = tmp_path / "entity_process_times.csv"
    _write(path, [
        "1,screen,05/01/2026 09:00:00,05/01/2026 09:10:00",
        "1,report,05/01/2026 09:10:00,05/01/2026 09:25:00",
        "2,screen,05/01/2026 09:00:00,05/01/2026 09:30:00",
        "2,report,05/01/2026 09:30:00,05/01/2026 09:40:00",
        "3,screen,05/01/2026 10:00:00,05/01/2026 10:05:00",
        "3,report,05/01/2026 10:05:00,05/01/2026 10:10:00",
        "4,screen,05/01/2026 10:00:00,05/01/2026 10:20:00",
        "4,report,05/01/2026 10:20:00,05/01/2026 10:50:00",
    ])

    summary = _results().report_kpis(path)

    assert summary["length_of_stay"] == {
        "n": 4,
        "median": 32.5,
        "q1": 21.25,
        "q3": 42.5,
        "iqr": 21.25,
        "min": 10.0,
        "max": 50.0,
    }
    assert summary["waiting_times"]["screen"] == {
        "n": 4,
        "median": 15.0,
        "q1": 8.75,
        "q3": 22.5,
        "iqr": 13.75,
        "min": 5.0,
        "max": 30.0,
    }
    assert summary["waiting_times"]["report"] == {
        "n": 4,
        "median": 12.5,
        "q1": 8.75,
        "q3": 18.75,
        "iqr": 10.0,
        "min": 5.0,
        "max": 30.0,
    }
    printed = capsys.readouterr().out
    assert "Length of stay (minutes)" in printed
    assert "32.5" in printed and "21.25" in printed and "50" in printed
    assert "screen" in printed and "15" in printed
    assert "report" in printed and "12.5" in printed
    assert summary["moving_averages"]["window"] == 10
    assert summary["moving_averages"]["length_of_stay"] == [25.0, 32.5, 25.0, 31.25]


def test_report_kpis_with_one_visit_and_an_empty_file(tmp_path, capsys):
    path = tmp_path / "entity_process_times.csv"
    _write(path, [
        "1,screen,05/01/2026 09:00:00.500000,05/01/2026 09:10:00.500000",
    ])
    summary = _results().report_kpis(path)
    assert summary["length_of_stay"]["median"] == 10.0
    assert summary["length_of_stay"]["iqr"] == 0.0
    assert summary["waiting_times"]["screen"]["min"] == 10.0
    assert summary["waiting_times"]["screen"]["max"] == 10.0

    empty = tmp_path / "empty.csv"
    _write(empty, [])
    summary = _results().report_kpis(empty)
    assert summary["length_of_stay"]["n"] == 0
    assert summary["length_of_stay"]["median"] is None
    assert summary["waiting_times"] == {}
    assert "no completed process visits" in capsys.readouterr().out


def test_moving_average_chart_is_part_of_the_returned_report(tmp_path):
    path = tmp_path / "entity_process_times.csv"
    _write(path, [
        "1,screen,05/01/2026 09:00:00,05/01/2026 09:10:00",
        "1,report,05/01/2026 09:10:00,05/01/2026 09:25:00",
        "2,screen,05/01/2026 09:00:00,05/01/2026 09:30:00",
        "2,report,05/01/2026 09:30:00,05/01/2026 09:40:00",
        "3,screen,05/01/2026 10:00:00,05/01/2026 10:05:00",
        "3,report,05/01/2026 10:05:00,05/01/2026 10:10:00",
        "4,screen,05/01/2026 10:00:00,05/01/2026 10:20:00",
        "4,report,05/01/2026 10:20:00,05/01/2026 10:50:00",
    ])

    report = _results().report_kpis(path, window=2)

    assert report["moving_averages"]["length_of_stay"] == [25.0, 32.5, 25.0, 30.0]
    assert report["moving_averages"]["waiting_times"]["screen"] == [10.0, 20.0, 17.5, 12.5]
    assert report["moving_averages"]["waiting_times"]["report"] == [15.0, 12.5, 7.5, 17.5]
    assert len(report.figure.axes) == 1
    assert report.figure.axes[0].get_title() == "Length of stay"
    with_waiting = _results().report_kpis(path, window=2, waiting_time_graph=True)
    assert with_waiting.figure.axes[1].get_title() == "Waiting time"
    bundle = report._repr_mimebundle_()
    assert "Length of stay (minutes)" in bundle["text/plain"]
    assert "<table>" in bundle["text/html"]
    assert "Moving average window: 2 entities" in bundle["text/html"]
    assert 'alt="Length of stay"' in bundle["text/html"]
    assert "data:image/png;base64," in bundle["text/html"]
    png = report._png()
    assert png.startswith(b"\x89PNG")

    with pytest.raises(ValueError, match="window"):
        _results().report_kpis(path, window=0)


def test_report_kpis_rejects_a_file_that_is_not_entity_process_times(tmp_path):
    path = tmp_path / "times.csv"
    path.write_text("entity,start,end\n1,05/01/2026 09:00:00,05/01/2026 09:10:00\n")
    with pytest.raises(ValueError, match="columns"):
        _results().report_kpis(path)

    _write(path, ["1,screen,05/01/2026 09:10:00,05/01/2026 09:00:00"])
    with pytest.raises(ValueError, match="exit is before entry"):
        _results().report_kpis(path)


class _Pool:
    def __init__(self, name, capacity):
        self.name = name
        self.capacity = capacity


def _results_until(minutes, resources=()):
    return Results(datetime(2026, 1, 5, 9, 0), minutes, 1, [], list(resources), [])


def _write_usage(path, rows):
    lines = ["resource,capacity,amount,granted,released", *rows]
    path.write_text("\n".join(lines) + "\n")


def test_report_utilisation_uses_grant_and_release_times(tmp_path, capsys):
    path = tmp_path / "resource_usage_times.csv"
    _write_usage(path, [
        "bench,1,1,05/01/2026 09:00:00,05/01/2026 09:50:00",
        "nurse,2,1,05/01/2026 09:00:00,05/01/2026 09:20:00",
        "nurse,2,1,05/01/2026 09:00:00,05/01/2026 09:40:00",
    ])
    results = _results_until(100, [_Pool("scope", 1)])
    summary = results.report_utilisation(path)

    assert summary["bench"] == {
        "capacity": 1.0,
        "busy_minutes": 50.0,
        "available_minutes": 100.0,
        "utilisation": 50.0,
    }
    assert summary["nurse"]["busy_minutes"] == 60.0
    assert summary["nurse"]["utilisation"] == 30.0
    assert summary["scope"]["busy_minutes"] == 0.0
    assert summary["scope"]["utilisation"] == 0.0
    printed = capsys.readouterr().out
    assert "  bench: 50%" in printed
    assert "  nurse: 30%" in printed
    assert "  scope: 0%" in printed


def test_equipment_batch_counts_as_one_unit_of_capacity(tmp_path):
    start = datetime(2026, 1, 5, 9, 0)
    env = simpy.Environment()
    stainer = Equipment(env, capacity=1, batch_size=2, name="stainer")

    def work(env):
        first = stainer.request()
        second = stainer.request()
        yield first
        yield env.timeout(10)
        stainer.release(first)
        yield env.timeout(5)
        stainer.release(second)

    env.process(work(env))
    env.run(until=40)
    results = Results(start, 40, 1, [], [stainer], [])
    path = results.write_resource_times(tmp_path)
    with path.open(newline="") as output:
        assert list(csv.reader(output)) == [
            ["resource", "capacity", "amount", "granted", "released"],
            ["stainer", "1.0", "1.0", "05/01/2026 09:00:00", "05/01/2026 09:15:00"],
        ]
    summary = results.report_utilisation(path)
    assert summary["stainer"]["busy_minutes"] == 15.0
    assert summary["stainer"]["utilisation"] == 37.5


def test_a_hold_open_at_the_end_is_released_at_the_simulation_end(tmp_path):
    start = datetime(2026, 1, 5, 9, 0)
    env = simpy.Environment()
    bench = BaseResource(env, 1, name="bench")

    def work(env):
        usage = bench.request()
        yield usage
        yield env.timeout(100)
        bench.release(usage)

    env.process(work(env))
    env.run(until=30)
    results = Results(start, 30, 1, [], [bench], [])
    path = results.write_resource_times(tmp_path)
    with path.open(newline="") as output:
        rows = list(csv.reader(output))
    assert rows[1][3:] == ["05/01/2026 09:00:00", "05/01/2026 09:30:00"]
    assert results.report_utilisation(path)["bench"]["utilisation"] == 100.0


def test_report_utilisation_rejects_a_bad_resource_file(tmp_path):
    path = tmp_path / "usage.csv"
    path.write_text("resource,start,end\nbench,05/01/2026 09:00:00,05/01/2026 09:10:00\n")
    with pytest.raises(ValueError, match="columns"):
        _results_until(30).report_utilisation(path)

    _write_usage(path, ["bench,1,1,05/01/2026 09:10:00,05/01/2026 09:00:00"])
    with pytest.raises(ValueError, match="released is before granted"):
        _results_until(30).report_utilisation(path)
