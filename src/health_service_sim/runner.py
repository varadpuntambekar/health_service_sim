"""Start a simulation: the clock, the start date, and the user's model."""

import random
from dataclasses import dataclass, field
from datetime import datetime

from simpy import Environment

from health_service_sim.generator import Generator
from health_service_sim.process import Process
from health_service_sim.resources import BaseResource
from health_service_sim.results import Results, format_timestamp, show_kpis


@dataclass
class Setup:
    """The processes, resources, and generators a model is made of.

    The function passed to :func:`run` returns one of these. Each list may
    only contain that kind of object. A human resource or a piece of
    equipment counts as a resource.

    Parameters
    ----------
    processes : list of Process, optional
        Pathway steps. Default is an empty list.
    resources : list of BaseResource, optional
        Staff and equipment, including subclasses. Default is an empty list.
    generators : list of Generator, optional
        Arrival processes. Default is an empty list.

    Attributes
    ----------
    processes : list of Process
        Pathway steps.
    resources : list of BaseResource
        Staff and equipment.
    generators : list of Generator
        Arrival processes.

    See Also
    --------
    run
    Process
    BaseResource
    Generator
    """

    processes: list[Process] = field(default_factory=list)
    resources: list[BaseResource] = field(default_factory=list)
    generators: list[Generator] = field(default_factory=list)

    def __post_init__(self):
        self.processes = _only(self.processes, Process, "processes")
        self.resources = _only(self.resources, BaseResource, "resources")
        self.generators = _only(self.generators, Generator, "generators")


def run(start: datetime, until, random_seed: int, setup, output_dir="results") -> Results:
    """Run a simulation and return its results.

    ``start`` is the date and time of simulation minute 0. ``until`` is either
    a number of minutes after ``start``, or the datetime at which the run
    stops. You write ``setup(env, start)`` yourself and pass it in. That
    function builds the model and returns a :class:`Setup`.

    The simulation clock, ``env.now``, is minutes from ``start``. Pass
    ``start`` into each human resource and generator so they share that date.
    A CSV of each entity's entry and exit at every process is written to
    ``output_dir``, and a second CSV records when each resource was granted
    and released. Length of stay, process waiting time, and resource
    utilisation are read back from those files and printed.

    Parameters
    ----------
    start : datetime
        Date and time of simulation minute 0.
    until : float or datetime
        Minutes after ``start``, or the datetime at which the run stops.
        Must be after ``start``.
    random_seed : int
        Seed passed to ``random.seed`` before ``setup`` is called.
    setup : callable
        ``setup(env, start)`` returns a :class:`Setup`.
    output_dir : path-like, optional
        Folder for the two CSV files. Default is ``'results'``.

    Returns
    -------
    Results
        Clock, model objects, written files, and the printed KPI summaries.
    """
    if not isinstance(start, datetime):
        raise TypeError("start must be a datetime")
    if isinstance(random_seed, bool) or not isinstance(random_seed, int):
        raise TypeError("random_seed must be an integer")
    horizon = _horizon_minutes(start, until)

    random.seed(random_seed)
    env = Environment()
    defined = setup(env, start)
    if not isinstance(defined, Setup):
        raise TypeError("setup must return a Setup")
    env.run(until=horizon)
    results = Results(
        start,
        horizon,
        random_seed,
        defined.processes,
        defined.resources,
        defined.generators,
    )
    entity_times = results.write_entity_times(output_dir)
    resource_times = results.write_resource_times(output_dir)
    print(f"Simulation started at {format_timestamp(start)}")
    print(f"Entities processed: {len(results.exited)}")
    show_kpis(results.report_kpis(entity_times))
    results.report_utilisation(resource_times)
    return results


def _horizon_minutes(start: datetime, until) -> float:
    if isinstance(until, datetime):
        minutes = (until - start).total_seconds() / 60
    elif isinstance(until, bool) or not isinstance(until, (int, float)):
        raise TypeError("until must be a number of minutes or an end datetime")
    else:
        minutes = float(until)
    if minutes <= 0:
        raise ValueError("until must be after the simulation start")
    return minutes


def _only(values, kind, label: str) -> list:
    if isinstance(values, (str, bytes)) or not isinstance(values, (list, tuple)):
        raise TypeError(f"{label} must be a list of {kind.__name__}")
    items = list(values)
    for item in items:
        if not isinstance(item, kind):
            raise TypeError(
                f"{label} must contain {kind.__name__} objects, "
                f"not {type(item).__name__}"
            )
    return items
