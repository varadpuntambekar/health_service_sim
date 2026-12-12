# health_service_sim

`health_service_sim` is a discrete-event simulation package for healthcare pathways. A pathway is a sequence of steps. People or specimens arrive, wait for staff or equipment, spend a sampled service time at each step, and then leave. The simulation clock is minutes from a start date and time.

The package is built on [SimPy](https://simpy.readthedocs.io/). You describe the pathway in Python, call `run`, and get length of stay, time spent at each step, and resource utilisation.

```bash
pip install health-service-sim
```

Until the package is on PyPI, install it from a checkout of this repository:

```bash
pip install -e .
```

A worked example is in `examples/emergency_room.ipynb`: a round-the-clock emergency department with triage, diagnosis, and treatment.

## How a model fits together

You write a function `setup(env, start)` and pass it to `run`. That function builds three lists and returns a `Setup`:

- **Processes** are the steps, such as triage or staining. Build them from the end of the pathway backwards, because each step needs its next step to already exist.
- **Resources** are the staff and equipment those steps request.
- **Generators** create the entities and send them into the first step.

`run` seeds the random number generator, runs the model until the time you give, writes two CSV files, and prints the KPIs.

```python
from datetime import datetime, time, timedelta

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

    nurses = HumanResource(env, 3, start, shift, name="nurses")
    treatment = Process(env, "treatment", [nurses], service(20))

    arrivals = Generator(
        env,
        name="patients",
        entity_class=Patient,
        first_stage=treatment,
        working_days=list(range(7)),
        working_hours=(0, 24),
        arrival_params={"distribution": "constant", "params": {"rate": 72}},
        simulation_start_datetime=start,
    )
    return Setup(
        processes=[treatment],
        resources=[nurses],
        generators=[arrivals],
    )


start = datetime(2026, 1, 5)
results = run(start, start + timedelta(days=2), random_seed=1, setup=setup)
```

`env.now` is minutes after `start`. Pass that same `start` into every `HumanResource` and `Generator`.

## Entities

An entity is one person or specimen moving through the pathway. A generator constructs it and can attach extra fields.

### `Entity`

The base class. `id` is the identifier written to the result files. `arrival_time` is the simulation minute the generator created it. `exit_time` stays empty until a step with no next step lets the entity leave.

### `Patient`

A patient. Use it directly, or pass the class to a `Generator` as `entity_class`. It has the same fields as `Entity`.

### `CytoSlide`

A cytology slide. `is_pap` marks a Pap smear and `is_positive` marks an abnormal result. A generator can set either field through `entity_properties`. The printed form is `Slide(...)`.

## Arrivals

### `Generator`

Creates entities during the days and hours you allow. Time is minutes from the simulation start.

`working_days` uses `0` for Monday through `6` for Sunday. `working_hours` is a half-open window on a 24-hour clock, so `(9, 16)` is 09:00 until 16:00 and `(0, 24)` stays open all day. Outside that window the generator waits.

Each new entity is `entity_class(id=..., arrival_time=..., **properties)`. If `first_stage` is set, the entity is handed to that process with `add_item`. `entity_properties` is either a fixed dictionary or a function that returns a new dictionary for every entity.

The gap between arrivals comes from `arrival_params`:

| Distribution | Meaning                             | Parameters                            |
| ------------ | ----------------------------------- | ------------------------------------- |
| `constant`   | Even spacing                        | `rate`: mean entities per working day |
| `poisson`    | Exponential gaps, a Poisson process | `rate`: mean entities per working day |
| `uniform`    | Each gap drawn independently        | `min` and `max`, in minutes           |

Arrival draws use the standard-library `random` module, so the seed passed to `run` applies here.

## The pathway

### `Process`

One step, such as triage or screening. Entities arrive through `add_item`. The step requests `resources_requested` in list order, holds them together for a sampled service time, releases them, and sends the entities to `next_process`. With no next process, the entities leave the pathway.

Service time is `service_time_params`:

| Distribution  | Parameters                  |
| ------------- | --------------------------- |
| `constant`    | `mean`, in minutes          |
| `exponential` | `mean`, in minutes          |
| `uniform`     | `min` and `max`, in minutes |

Set `is_batched=True` and `batch_size` when a step must wait for a full batch and then serve those entities together. Separate batches can still run at the same time, up to the capacity of the resources.

`completed` stores one record per finished run, including arrival, start, and finish. `exited` stores the entities that left the pathway at this step.

## Shifts and resources

Resources are pools of capacity. A process asks for some of that capacity, waits until it is free, holds it for the service time, and gives it back. Requests are granted in the order they were made. Capacity is a float, so a pool can represent a fraction of a person.

### `TimeSlot`

One interval of a shift, on the weekdays you list. The interval is half-open: `start_time` is included and `end_time` is not. A start later than the end crosses midnight, so Monday 22:00–06:00 covers Monday evening and Tuesday up to 06:00.

A slot cannot start and end at the same clock time. A round-the-clock day uses `datetime.time.min` through `datetime.time.max`.

### `Schedule`

A named shift made of one or more `TimeSlot` objects. A person is available when the clock falls inside any one of those slots. Add slots with `add_time_slot`, or pass them to the constructor.

### `ResourceRequest`

The object returned by `request`. Yield it in a SimPy process to wait until the capacity is granted. `waiting_time` is the minutes from the request to the grant. `holding_time` is the minutes from the grant until release, or until now if the request is still held. A resource can be granted before the process starts, when the process is still waiting for another resource.

### `BaseResource`

The pool itself. `capacity` is the total, `in_use` is what is currently held, and `available` is the difference. `queue` is the requests still waiting, oldest first. `usage_log` records each completed hold as the amount, the grant time, and the release time.

`request(amount)` asks for that much capacity. `release` gives it back. A plain `BaseResource` can be requested at any time of day.

### `HumanResource`

A person, or a group of people in the same role, who can be requested only during a `Schedule`. A request made off shift waits until the next opening and until the capacity is free. A request that has already been granted stays held until the process releases it, even if the shift ends in between.

`capacity` is how many of that role can be with an entity at once. `simulation_start_datetime` must be the same start value passed to `run`, so the shift lines up with the simulation clock.

### `Equipment`

A machine that starts a run only when a full batch is waiting. `capacity` is how many batches can run at the same time. `batch_size` is how many items are required to start one batch. One request is one item. The machine stays occupied until every item in that batch has been released, and a short queue is not granted. In the usage file, one batch is one unit of capacity.

## Running the model and reading the results

### `Setup`

The three lists `setup` returns: `processes`, `resources`, and `generators`. Each list may contain only that kind of object. A `HumanResource` or an `Equipment` counts as a resource.

### `run`

`run(start, until, random_seed, setup, output_dir="results")` runs the model and returns a `Results`.

`start` is the date and time of simulation minute 0. `until` is either a number of minutes after `start`, or the datetime at which the run stops. `random_seed` is applied before `setup` is called. Two CSV files are written to `output_dir`, and the KPIs are printed.

### `Results`

The clock, the model objects, and the entities that left. `at(minutes)` converts a simulation minute back to a datetime. `files` lists the CSVs written for this run. `kpis` holds the summaries after they have been calculated. `exited` lists the entities that left, with the process, the exit time, and the length of stay.

`write_entity_times` writes `entity_process_times.csv` with columns `entity_id`, `process`, `entry`, and `exit`. Entry is when the entity reached that step. Exit is when the step finished it.

`write_resource_times` writes `resource_usage_times.csv` with columns `resource`, `capacity`, `amount`, `granted`, and `released`. A hold that is still open when the run stops is written as released at the simulation end.

`run` calls both writers for you.

### `KpiReport`

The table and chart returned by `Results.report_kpis`. In a notebook it renders the table and the chart together. In a script the table is printed. `report["length_of_stay"]` is that summary. The same report also holds `waiting_times` and `moving_averages`, and `report.figure` is the Matplotlib figure.

## What the KPIs mean

**Length of stay** is the pathway turnaround time: the minutes from an entity's earliest entry to its latest exit.

**Waiting time** for a process is the minutes from that visit's entry to its exit. With only those two timestamps, the queue and the service cannot be separated, so the figure includes both.

Each of those KPIs is reported as the number of observations, the median, the interquartile range, the first and third quartiles, the minimum, and the maximum. Quartiles use the inclusive method.

A trailing moving average is also calculated, in exit-time order. The default window is the last 10 entities, and the first entities use a shorter window. The chart shows length of stay. Pass `waiting_time_graph=True` to add a second panel for waiting time.

**Utilisation** is the percentage of capacity in use from the simulation start until it ends: busy amount-minutes divided by capacity times that full length. A resource with no recorded holds is idle and is reported as 0%. The denominator is the whole run, including time outside a shift. `report_utilisation` prints this and stores it on `results.kpis["utilisation"]`.

## Documentation

The class docstrings are NumPy style. Build the HTML with the PyData Sphinx Theme:

```bash
pip install -e ".[docs]"
python -m sphinx -b html docs docs/_build/html
```

Open `docs/_build/html/index.html`. In a Python session, `help(health_service_sim.Process)` shows the same text for one class.

## Licence

MIT. Copyright 2026 Varad Puntambekar.
