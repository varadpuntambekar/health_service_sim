"""Patients and slides that a generator can construct."""

import simpy

from health_service_sim.entities import CytoSlide, Patient
from health_service_sim.generator import Generator


def test_patient_and_slide_can_be_created_directly():
    patient = Patient(id=3, arrival_time=15)
    slide = CytoSlide(id=4, arrival_time=20, is_pap=True, is_positive=False)

    assert patient.id == 3
    assert patient.arrival_time == 15
    assert patient.exit_time is None
    assert (slide.id, slide.is_pap, slide.is_positive) == (4, True, False)
    assert repr(slide) == "Slide(4, pap=True, positive=False)"


def test_generator_builds_slides_with_their_properties():
    env = simpy.Environment()
    created = []

    class FirstProcess:
        def add_item(self, entity):
            created.append(entity)

    Generator(
        env,
        "slides",
        CytoSlide,
        first_stage=FirstProcess(),
        working_days=list(range(7)),
        working_hours=(0, 24),
        arrival_params={"distribution": "constant", "params": {"rate": 1}},
        entity_properties={"is_pap": True, "is_positive": False},
    )
    env.run(until=1)

    slide = created[0]
    assert isinstance(slide, CytoSlide)
    assert slide.id == 1
    assert slide.arrival_time == 0
    assert slide.is_pap is True
    assert slide.is_positive is False
