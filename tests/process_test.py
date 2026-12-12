"""Resource order, service time, and batching for a process step."""

import random

import pytest
import simpy

from health_service_sim.process import Process
from health_service_sim.resources import BaseResource


class Slide:
    def __init__(self, name):
        self.name = name


def _constant(mean):
    return {"distribution": "constant", "params": {"mean": mean}}


def test_process_requests_resources_in_order_then_runs_the_service():
    env = simpy.Environment()
    nurse = BaseResource(env, capacity=1, name="nurse")
    microscope = BaseResource(env, capacity=1, name="microscope")
    held = nurse.request()
    sink = Process(env, "done", [], _constant(0))
    screen = Process(
        env,
        "screen",
        [nurse, microscope],
        _constant(10),
        next_process=sink,
    )

    def free_nurse(env):
        yield env.timeout(5)
        nurse.release(held)

    env.process(free_nurse(env))
    screen.add_item(Slide("s1"))
    env.run(until=1)

    assert microscope.in_use == 0
    assert microscope.queue == ()
    assert len(nurse.queue) == 1

    env.run(until=16)
    assert screen.completed[0]["started"] == 5
    assert screen.completed[0]["finished"] == 15
    assert screen.completed[0]["service_time"] == 10
    assert screen.completed[0]["resource_wait"] == 5
    assert [step["name"] for step in screen.completed[0]["resources"]] == ["nurse", "microscope"]
    assert screen.completed[0]["resources"][0]["waiting_time"] == 5
    assert screen.completed[0]["resources"][1]["waiting_time"] == 0
    assert sink.completed[0]["entities"][0].name == "s1"
    assert sink.exited[0]["entity"].name == "s1"
    assert sink.exited[0]["exit_time"] == 15
    assert screen.exited == []
    assert nurse.in_use == 0
    assert microscope.in_use == 0


def test_batched_process_waits_for_the_batch_then_serves_it_once():
    env = simpy.Environment()
    machine = BaseResource(env, capacity=1, name="stainer")
    stain = Process(
        env,
        "stain",
        [machine],
        _constant(4),
        is_batched=True,
        batch_size=2,
    )

    def arrive(env, entity, at):
        yield env.timeout(at)
        stain.add_item(entity)

    first, second = Slide("a"), Slide("b")
    env.process(arrive(env, first, 0))
    env.process(arrive(env, second, 7))
    env.run(until=6)
    assert machine.in_use == 0
    assert stain.completed == []

    env.run(until=12)
    assert stain.completed[0]["entities"] == [first, second]
    assert stain.completed[0]["started"] == 7
    assert stain.completed[0]["finished"] == 11
    assert machine.in_use == 0
    assert [item["exit_time"] for item in stain.exited] == [11, 11]
    assert first.exit_time == 11 and second.exit_time == 11


def test_separate_runs_can_hold_the_resource_together():
    env = simpy.Environment()
    bench = BaseResource(env, capacity=2, name="bench")
    read = Process(env, "read", [bench], _constant(10))
    read.add_item(Slide("a"))
    read.add_item(Slide("b"))
    env.run(until=1)
    assert bench.in_use == 2
    assert len(read.completed) == 0
    env.run(until=11)
    assert len(read.completed) == 2
    assert bench.in_use == 0
    assert [item["exit_time"] for item in read.exited] == [10, 10]


def test_service_time_samples_and_bad_parameters_are_rejected():
    env = simpy.Environment()
    step = Process(
        env,
        "wait",
        [],
        {"distribution": "uniform", "params": {"min": 2, "max": 5}},
    )
    random.seed(1)
    draws = [step.sample_service_time() for _ in range(20)]
    assert all(2 <= draw <= 5 for draw in draws)

    with pytest.raises(ValueError):
        Process(env, "stain", [], _constant(1), is_batched=True, batch_size=None)
    with pytest.raises(ValueError):
        Process(env, "stain", [], {"distribution": "poisson", "params": {"rate": 1}})
