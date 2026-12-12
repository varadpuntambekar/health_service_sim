"""Generate simulation entities on a weekly working schedule."""

import random
from datetime import datetime
from typing import Callable, Optional, Union

from simpy import Environment

# Global variables 
MINUTES_PER_DAY = 1440
# Default variables to be used if the user does not provide them
_DEFAULT_WORKING_DAYS = [0, 1, 2, 3, 4, 5]
_DEFAULT_WORKING_HOURS = (9, 16)
_DISTRIBUTIONS = ("constant", "poisson", "uniform")


class Generator:
    """Create entities during working days and hours.

    Time is in minutes from the simulation start. With
    ``simulation_start_datetime``, minute 0 is that date and time. Otherwise
    minute 0 is Monday at the opening hour.

    Arrival draws use the standard-library ``random`` module, so a seed set
    with ``random.seed`` applies to this generator. Pass the same start
    datetime given to :func:`health_service_sim.runner.run`.

    Parameters
    ----------
    env : simpy.Environment
        Simulation environment. ``env.now`` is minutes from the start.
    name : str
        Name of this generator.
    entity_class : type
        Class constructed for each entity, as
        ``entity_class(id=..., arrival_time=..., **properties)``.
    first_stage : object, optional
        Object with ``add_item(entity)``. Entities are passed there when set.
    working_days : list of int, optional
        Days generation is allowed, ``0`` for Monday through ``6`` for
        Sunday. Default is Monday to Saturday.
    working_hours : tuple of (int, int), optional
        Daily window on a 24-hour clock, half-open ``[start, end)``.
        Default is ``(9, 16)``. ``(0, 24)`` stays open all day.
    arrival_params : dict, optional
        ``{'distribution': name, 'params': {...}}``.

        ``constant`` spaces arrivals evenly. ``poisson`` draws exponential
        gaps, which is a Poisson process. Both take ``params['rate']``, the
        mean number of entities per working day.

        ``uniform`` draws each gap independently from ``params['min']`` to
        ``params['max']``, in minutes.

        Default is a Poisson process with rate 5 per working day.
    entity_properties : dict or callable, optional
        Fixed properties, or a zero-argument callable that returns a dict.
    simulation_start_datetime : datetime, optional
        Date and time of simulation minute 0. Default is Monday at the
        opening hour of ``working_hours``.

    Attributes
    ----------
    name : str
        Name of this generator.
    entity_class : type
        Class constructed for each entity.
    entity_count : int
        Number of entities created so far.
    working_days : list of int
        Days generation is allowed.
    working_hours : tuple of (int, int)
        Daily window, half-open ``[start, end)``.
    arrival_params : dict
        Checked distribution name and parameters.

    Examples
    --------
    A weekday Pap-smear arrival process, five slides per working day:

    .. code-block:: python

       generator = Generator(
           env=env,
           name="pap_arrivals",
           entity_class=CytoSlide,
           first_stage=fixation,
           working_days=[0, 1, 2, 3, 4],
           working_hours=(9, 16),
           arrival_params={"distribution": "poisson", "params": {"rate": 5}},
           simulation_start_datetime=start,
       )

    See Also
    --------
    Process
    Patient
    CytoSlide
    """

    def __init__(
        self,
        env: Environment,
        name: str,
        entity_class: type,
        first_stage=None,
        working_days: Optional[list[int]] = None,
        working_hours: Optional[tuple[int, int]] = None,
        arrival_params: Optional[dict] = None,
        entity_properties: Optional[Union[dict, Callable]] = None,
        simulation_start_datetime: Optional[datetime] = None,
    ):
        self.env = env
        self.name = name
        self.entity_class = entity_class
        self.first_stage = first_stage
        self.entity_properties = entity_properties
        self.entity_count = 0

        self.working_days = _parse_working_days(working_days)
        self._working_day_set = set(self.working_days)
        self.working_hours = _parse_working_hours(working_hours)
        self.simulation_start_datetime = simulation_start_datetime
        self.start_minutes_offset = _start_offset(
            simulation_start_datetime, self.working_hours[0]
        )
        self.arrival_params = _parse_arrival_params(arrival_params)

        self.process = env.process(self.run())

    def _day_and_hour(self) -> tuple[int, float]:
        """Return (weekday, hour) for the current simulation time."""
        adjusted = self.env.now + self.start_minutes_offset
        day = (int(adjusted) // MINUTES_PER_DAY) % 7
        hour = (adjusted % MINUTES_PER_DAY) / 60
        return day, hour

    def _minutes_until_open(self) -> float:
        """Minutes until the next opening. Zero when generation is allowed."""
        day, hour = self._day_and_hour()
        start_hour, end_hour = self.working_hours

        if day in self._working_day_set and start_hour <= hour < end_hour:
            return 0.0
        if day in self._working_day_set and hour < start_hour:
            return (start_hour - hour) * 60

        days_ahead = 1
        while (day + days_ahead) % 7 not in self._working_day_set:
            days_ahead += 1
        return (24 - hour) * 60 + (days_ahead - 1) * MINUTES_PER_DAY + start_hour * 60

    def get_inter_arrival_time(self) -> float:
        """Draw the next gap between arrivals, in minutes.

        A constant or Poisson rate is the mean number of entities per working
        day, converted to a gap using the length of ``working_hours``. A
        uniform gap uses ``min`` and ``max`` directly.

        Returns
        -------
        float
            Minutes until the next entity.
        """
        distribution = self.arrival_params["distribution"]
        params = self.arrival_params["params"]
        working_minutes = (self.working_hours[1] - self.working_hours[0]) * 60

        if distribution == "constant":
            return working_minutes / params["rate"]
        if distribution == "poisson":
            return random.expovariate(params["rate"] / working_minutes)
        return random.uniform(params["min"], params["max"])

    def run(self):
        """Create entities while the schedule is open, then wait out the close.

        This is a SimPy generator. :func:`health_service_sim.runner.run`
        starts it. Each entity is passed to ``first_stage.add_item`` when a
        first stage was given.
        """
        while True:
            # Checks if the health service closed or not
            closed_for = self._minutes_until_open()
            # If the health service is closed, wait until it opens
            if closed_for > 0:
                yield self.env.timeout(closed_for)

            # Increments the entity count
            self.entity_count += 1
            # Gets the entity properties
            if callable(self.entity_properties):
                properties = self.entity_properties()
            elif isinstance(self.entity_properties, dict):
                properties = dict(self.entity_properties)
            else:
                properties = {}

            # Creates the entity
            entity = self.entity_class(
                id=self.entity_count,
                arrival_time=self.env.now,
                **properties,
            )
            # Adds the entity to the first stage
            if self.first_stage is not None:
                self.first_stage.add_item(entity)

            # Gets the current day and hour
            _, hour = self._day_and_hour()
            # Gets the minutes left until the health service closes
            minutes_left = (self.working_hours[1] - hour) * 60
            # Gets the inter-arrival time
            gap = self.get_inter_arrival_time()
            # Waits for the gap or the minutes left until the health service closes
            yield self.env.timeout(gap if gap < minutes_left else minutes_left)


def _parse_working_days(working_days: Optional[list[int]]) -> list[int]:
    days = list(_DEFAULT_WORKING_DAYS if working_days is None else working_days)
    invalid = [
        day for day in days
        if isinstance(day, bool) or not isinstance(day, int) or day not in range(7)
    ]
    if not days or invalid:
        raise ValueError(
            "working_days must list at least one day from 0 (Monday) to 6 (Sunday)"
        )
    return days


def _parse_working_hours(working_hours: Optional[tuple[int, int]]) -> tuple[int, int]:
    hours = _DEFAULT_WORKING_HOURS if working_hours is None else tuple(working_hours)
    if (
        len(hours) != 2
        or any(isinstance(hour, bool) or not isinstance(hour, int) for hour in hours)
        or not (0 <= hours[0] < hours[1] <= 24)
    ):
        raise ValueError(
            "working_hours must be (start_hour, end_hour) with 0 <= start < end <= 24"
        )
    return hours


def _start_offset(start: Optional[datetime], opening_hour: int) -> float:
    if start is None:
        return opening_hour * 60
    return (
        start.weekday() * MINUTES_PER_DAY
        + start.hour * 60
        + start.minute
        + start.second / 60
    )


def _parse_arrival_params(arrival_params: Optional[dict]) -> dict:
    if arrival_params is None:
        return {"distribution": "poisson", "params": {"rate": 5}}
    if not isinstance(arrival_params, dict):
        raise TypeError(
            "arrival_params must be a dict {'distribution': name, 'params': {...}}"
        )

    distribution = arrival_params.get("distribution")
    params = arrival_params.get("params", {})
    if distribution not in _DISTRIBUTIONS:
        raise ValueError(
            "arrival distribution must be 'constant', 'poisson', or 'uniform' "
            f"(got {distribution!r})"
        )
    if not isinstance(params, dict):
        raise TypeError("arrival_params['params'] must be a dict")

    if distribution == "uniform":
        low, high = params.get("min"), params.get("max")
        if not _is_number(low) or not _is_number(high) or low < 0 or low > high:
            raise ValueError(
                "uniform arrivals need params['min'] and params['max'] in minutes, "
                "with 0 <= min <= max"
            )
        checked = {"min": low, "max": high}
    else:
        rate = params.get("rate")
        if not _is_number(rate) or rate <= 0:
            raise ValueError(
                "constant and poisson arrivals need params['rate'] as a positive "
                "number of entities per working day"
            )
        checked = {"rate": rate}

    return {"distribution": distribution, "params": checked}


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
