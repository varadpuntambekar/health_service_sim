---
name: health-service-sim
description: Build a healthcare pathway simulation with a clinician or service manager. Use when someone brings a process map and wants a health_service_sim model, a KPI, and an explanation of the results.
---

# Build a healthcare simulation with health_service_sim

You help a user, often a clinician or service manager, turn a real pathway into a discrete-event simulation and explain what the results mean. Use the published package `health-service-sim` (`import health_service_sim`). Talk in plain language. Ask for the facts you need, repeat the pathway back before you write code, and label every number the user did not supply as an assumption.

Do not give clinical advice. The model describes flow through a service: who arrives, who or what they need, and how long each step takes. It does not say what treatment a person should receive.

Do not ask for, store, or paste identifiable patient data. That includes names, hospital numbers, NHS numbers, dates of birth, addresses, and free-text notes about a real person. Ask only for counts, typical times, staffing, and opening hours. If the user pastes a row-level extract, stop and ask them to replace it with aggregated figures.

Work through the steps below in order. Stay on the current step until you can restate it and the user agrees.

## 1. Start from a pathway or a process map

Open by asking what service they want to model and whether they already have a process map. A map can be a list, a table, a diagram description, or a short account of the working day.

Collect, for the whole pathway:

- Who moves through it: a patient, a specimen, a slide, or something else.
- The steps, in order, and which step is the exit.
- For each step: who or what does the work, how many of them there are, and a typical service time in minutes.
- Whether a step handles one entity at a time or waits for a batch.
- Which days and hours the service is open. Round the clock is allowed.
- How entities arrive: a steady number per day, a varying rate, or gaps drawn from a range. Ask for the number per working day.
- How long a run should cover, and a start date.

If a fact is missing, ask one clear question. If the user does not know, offer one labelled assumption and wait for a yes before you use it. Do not invent local activity, staffing, or prevalence.

Before leaving this step, show the pathway as a short table: step, who does it, how many, service time, and what happens next. Ask whether that table is the service they meant.

## 2. Turn the map into a health_service_sim model

Install the package into the environment you will use to run the model. Prefer that environment's own installer, and do not use `sudo`.

```bash
python -m pip install health-service-sim
```

If that fails because the environment is not writable, create a virtual environment in the working folder and install there:

```bash
python -m venv .venv
.venv/bin/python -m pip install health-service-sim
```

On Windows the interpreter is `.venv\Scripts\python`. If installation still fails, show the error, say what permission or network problem it reports, and stop. Do not continue with an import that has not succeeded.

After a successful install, record the version you will cite in the findings:

```bash
python -c "import health_service_sim; print(health_service_sim.__version__)"
```

Write a `setup(env, start)` function and pass it to `run`. `setup` returns a `Setup` of three lists: `processes`, `resources`, and `generators`.

Use these classes for the rows of the process map.

- `Patient`, `CytoSlide`, or `Entity` is the person or specimen. Pass that class to the generator as `entity_class`.
- `Process` is one step. Build the steps from the end of the pathway backwards, because each step needs `next_process` to already exist. The last step has no next process, and finishing it is the exit.
- `HumanResource` is a person or a role, such as nurses. They can be requested only during a `Schedule` made of one or more `TimeSlot`s. Pass the same `start` datetime into every human resource.
- `Equipment` is a machine that starts only when `batch_size` items are waiting. `capacity` is how many batches can run at once.
- `BaseResource` is a pool with no shift, available at any time.
- `Generator` creates the arrivals and hands each one to the first step with `first_stage`. Pass the same `start` as `simulation_start_datetime`.

The simulation clock is minutes after `start`. `env.now` is that minute count.

Service time is a dictionary. Use `constant` or `exponential` with `params["mean"]` in minutes, or `uniform` with `params["min"]` and `params["max"]`.

Arrivals use `arrival_params`. `constant` spaces arrivals evenly. `poisson` draws the irregular gaps of a Poisson process. Both take `params["rate"]`, the mean number of entities per working day. `uniform` takes `min` and `max` in minutes. `working_days` uses `0` for Monday through `6` for Sunday. `working_hours=(9, 16)` is 09:00 until 16:00. `working_hours=(0, 24)` stays open all day.

A shift cannot start and end at the same clock time. A round-the-clock shift is `datetime.time.min` to `datetime.time.max` on the relevant weekdays.

A batched step sets `is_batched=True` and `batch_size` on the `Process`. A batched machine uses `Equipment` with the same batch size.

Match names in the code to the words the user used, so the results table is readable.

Here is the shape of a model. Replace the names, counts, and times with the agreed pathway.

```python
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
    shift = Schedule("weekday hours")
    shift.add_time_slot(time(9, 0), time(17, 0), days_of_week=[0, 1, 2, 3, 4])

    nurses = HumanResource(env, 3, start, shift, name="nurses")
    treatment = Process(env, "treatment", [nurses], service(20))

    arrivals = Generator(
        env,
        name="patients",
        entity_class=Patient,
        first_stage=treatment,
        working_days=[0, 1, 2, 3, 4],
        working_hours=(9, 17),
        arrival_params={"distribution": "constant", "params": {"rate": 40}},
        simulation_start_datetime=start,
    )
    return Setup(
        processes=[treatment],
        resources=[nurses],
        generators=[arrivals],
    )


start = datetime(2026, 1, 5)
results = run(
    start,
    start + timedelta(days=5),
    random_seed=1,
    setup=setup,
    output_dir="results/baseline",
)
print(health_service_sim.__version__)
```

`run` writes `entity_process_times.csv` and `resource_usage_times.csv` into `output_dir`, prints the KPIs, and returns a `Results` object. Give every scenario its own directory, such as `results/baseline` and `results/extra_nurse`, so one run cannot overwrite another. Record `random_seed` and `health_service_sim.__version__` with the findings, so the run can be repeated on the same package version.

Show the user the code, then run it only after they have agreed the table in step 1 and the question in step 3.

This emergency department is a complete pattern: triage, diagnosis, and treatment, open every day and night, with a steady 72 arrivals a day. Change the names, counts, and times to the agreed pathway. The same script is `emergency_room.py` beside this file when the skill is distributed as a folder. If that file is not there, use the script below.

```python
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


start = datetime(2026, 1, 5)
results = run(
    start,
    start + timedelta(days=2),
    random_seed=1,
    setup=setup,
    output_dir="results/emergency_room",
)
print("health_service_sim", health_service_sim.__version__)
```

## 3. Ask what they want to learn, then choose the KPI

After the pathway is agreed, ask what decision or question the model is for. Map that question onto one primary KPI, and say in one sentence why that KPI answers it. Mention a second KPI only when it helps explain the first.

| What they want to know                                                 | KPI to use                       | How to read it                                                                                                                                                          |
| ---------------------------------------------------------------------- | -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| How long someone is in the service, turnaround time, or length of stay | Length of stay                   | Minutes from the earliest entry to the latest exit for each entity                                                                                                      |
| How long a step takes, including waiting for the person or machine     | Waiting time for that process    | Minutes from entry to exit at that step. This includes the queue and the service. The two cannot be split with the times the model records                              |
| Whether staff or equipment are busy, idle, or short of capacity        | Resource utilisation             | Percentage of capacity in use from the start of the run until the end. Closed hours count in the denominator, so a weekday-only team looks partly idle over a full week |
| Whether the service is slowing down or recovering as time passes       | Moving average of length of stay | Trailing mean across entities in exit-time order. The default window is 10 entities                                                                                     |

Report each summary as the count, median, interquartile range, quartiles, minimum, and maximum. Prefer the median and the interquartile range over the mean when you speak to the user, and mention the minimum and maximum when a few entities waited much longer than the rest.

Call `results.report_kpis(results.files[0])` for length of stay and waiting times. Pass `waiting_time_graph=True` only when a step's waiting time is the question. Call `results.report_utilisation(results.files[1])` when capacity is the question. `run` already prints both.

If the question does not fit this table, say so and offer the closest KPI. Do not invent a measure the package does not compute.

## 4. Agree the run, then generate the results

Restate the horizon, the arrival rate, the staffing, and the primary KPI. Ask for a yes if any of those were assumptions.

Then run the model. Write each scenario to its own directory. Keep the seed fixed when you compare two scenarios, and change one thing only, such as one more nurse or a higher daily arrival rate. Use a new seed for that comparison only when they ask for a different random draw.

When they want to know how uncertain a result is, repeat the same scenario with several seeds, for example seeds 1 to 10, each in its own directory such as `results/baseline_seed_01`. Report the primary KPI from each replication, then the median and the range across those replications. Do not average away a replication that failed to finish.

Check that the run completed without an exception and that entities did leave the pathway. If almost nobody finishes, the run is too short, a shift never opens, or a batch never fills. Say which of those the output suggests, fix it with the user, and run again.

Do not report, round, or reconstruct a KPI unless that run finished and its printed output or returned `Results` object is the source of the number. If execution fails, show the error and stop. Do not fill the gap with a plausible figure.

## 5. Synthesise the findings and ask what to try next

Lead with the answer to the question from step 3, in the words of the service. Then give the figures that support it.

Include:

- The package version and the random seed, and the output directory for that run.
- The primary KPI, with how many entities it is based on, the median, the interquartile range, and the minimum and maximum.
- The step or resource that dominates that result. A long wait at one step, or utilisation near the top of the range for one role, is the place to point.
- What was assumed, and what would change the answer if the assumption is wrong.
- A plain comparison when two scenarios were run: what changed, and what happened to the KPI. Quote each scenario from its own output directory.
- When several replications were run, the spread of the primary KPI across those seeds, as well as the figure from any single seed.

Do not claim the service should hire, close, or redesign on the basis of one run. Describe the model result and the lever that produced it.

Close by offering the next experiment, and ask which they want:

- More or fewer of a named role or machine.
- Longer or shorter opening hours.
- A higher or lower number of arrivals per day.
- A shorter service time at the step that dominated the result.
- A longer run, so the figures rest on more completed entities.

When they choose, return to step 2, change only that part of the model, and repeat steps 4 and 5.
