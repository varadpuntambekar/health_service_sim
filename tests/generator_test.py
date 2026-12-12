"""Three-day pap and non-pap arrival scenario for Generator."""

import random

import simpy

from health_service_sim.generator import Generator

MINUTES_PER_DAY = 1440
SIMULATION_LENGTH = 3 * MINUTES_PER_DAY
WORKING_DAYS = [0, 1, 2, 3, 4, 5]
WORKING_HOURS = (9, 16)


class TestSlide:
    __test__ = False

    def __init__(self, id, arrival_time, is_pap=False, is_positive=False):
        self.id = id
        self.arrival_time = arrival_time
        self.is_pap = is_pap
        self.is_positive = is_positive

    def __repr__(self):
        return f"Slide({self.id}, Pap={self.is_pap}, Pos={self.is_positive})"


class SlideLog:
    """Stand-in for the first lab stage. Keeps every slide the generator sends."""

    def __init__(self):
        self.slides = []

    def add_item(self, slide):
        self.slides.append(slide)


def test_pap_and_non_pap_arrivals_over_three_days():
    random.seed(5)
    env = simpy.Environment()
    pap_log = SlideLog()
    non_pap_log = SlideLog()

    # Pap smears, Monday-Saturday, 09:00-16:00, Poisson mean of 5 per day.
    pap_generator = Generator(
        env=env,
        name="pap_arrivals",
        entity_class=TestSlide,
        first_stage=pap_log,
        working_days=WORKING_DAYS,
        working_hours=WORKING_HOURS,
        arrival_params={
            "distribution": "poisson",
            "params": {"rate": 5},
        },
        entity_properties=lambda: {
            "is_pap": True,
            "is_positive": random.random() < 0.05,
        },
    )

    # Non-pap slides on the same schedule, evenly spaced at 10 per day.
    non_pap_generator = Generator(
        env=env,
        name="non_pap_arrivals",
        entity_class=TestSlide,
        first_stage=non_pap_log,
        working_days=WORKING_DAYS,
        working_hours=WORKING_HOURS,
        arrival_params={
            "distribution": "constant",
            "params": {"rate": 10},
        },
        entity_properties={"is_pap": False, "is_positive": False},
    )

    env.run(until=SIMULATION_LENGTH)

    pap_slides = pap_log.slides
    non_pap_slides = non_pap_log.slides
    assert pap_generator.entity_count == len(pap_slides)
    assert non_pap_generator.entity_count == len(non_pap_slides)

    # 7 working hours and 10 per day gives a slide every 42 minutes.
    # Three weekdays are open before the simulation stops on Thursday morning.
    gap = (WORKING_HOURS[1] - WORKING_HOURS[0]) * 60 / 10
    expected_times = [
        day * MINUTES_PER_DAY + i * gap for day in range(3) for i in range(10)
    ]
    assert [slide.arrival_time for slide in non_pap_slides] == expected_times
    assert [slide.id for slide in non_pap_slides] == list(range(1, 31))
    assert all(slide.is_pap is False and slide.is_positive is False for slide in non_pap_slides)

    assert pap_slides
    assert [slide.id for slide in pap_slides] == list(range(1, len(pap_slides) + 1))
    pap_times = [slide.arrival_time for slide in pap_slides]
    assert all(later > earlier for earlier, later in zip(pap_times, pap_times[1:]))
    for slide in pap_slides:
        assert slide.is_pap is True
        assert isinstance(slide.is_positive, bool)
        assert _is_open(slide.arrival_time)


def _is_open(sim_minutes):
    """True when a simulation minute falls in Monday-Saturday, 09:00-16:00."""
    adjusted = sim_minutes + WORKING_HOURS[0] * 60
    day = (int(adjusted) // MINUTES_PER_DAY) % 7
    hour = (adjusted % MINUTES_PER_DAY) / 60
    return day in WORKING_DAYS and WORKING_HOURS[0] <= hour < WORKING_HOURS[1]
