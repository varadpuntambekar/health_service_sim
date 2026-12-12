"""Round-the-clock emergency department used as a pattern by the skill.

Triage, diagnosis, and treatment, with a steady 72 arrivals a day.
Change the names, counts, and times to the pathway you agreed with the user.
"""

from datetime import datetime, time, timedelta

import health_service_sim
from health_service_sim import (
    Generator,
    HumanResource,
    Patient,
    Process,
    Schedule,
    Setup,
    run,
)


def service(mean):
    return {"distribution": "exponential", "params": {"mean": mean}}


def setup(env, start):
    shift = Schedule("round the clock")
    shift.add_time_slot(time.min, time.max, days_of_week=list(range(7)))

    receptionists = HumanResource(env, 2, start, shift, name="receptionists")
    nurses = HumanResource(env, 3, start, shift, name="nurses")
    doctors = HumanResource(env, 2, start, shift, name="doctors")

    treatment = Process(env, "treatment", [nurses], service(20))
    diagnosis = Process(
        env, "diagnosis", [doctors], service(25), next_process=treatment,
    )
    triage = Process(
        env, "triage", [receptionists], service(8), next_process=diagnosis,
    )

    arrivals = Generator(
        env,
        name="patients",
        entity_class=Patient,
        first_stage=triage,
        working_days=list(range(7)),
        working_hours=(0, 24),
        arrival_params={"distribution": "constant", "params": {"rate": 72}},
        simulation_start_datetime=start,
    )
    return Setup(
        processes=[triage, diagnosis, treatment],
        resources=[receptionists, nurses, doctors],
        generators=[arrivals],
    )


if __name__ == "__main__":
    start = datetime(2026, 1, 5)
    run(
        start,
        start + timedelta(days=2),
        random_seed=1,
        setup=setup,
        output_dir="results/emergency_room",
    )
    print("health_service_sim", health_service_sim.__version__)
