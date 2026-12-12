"""A health-service process: take resources in order, then run for a service time."""

import random

import simpy


class Process(simpy.events.Process):
    """One step in a pathway, such as triage or screening.

    Entities arrive through ``add_item``. Each run requests
    ``resources_requested`` in list order, holds them for a sampled service
    time, releases them, and sends the entities to ``next_process``. With no
    next process, each entity leaves the pathway.

    When ``is_batched`` is set, a run waits until ``batch_size`` entities are
    waiting and then serves them together. Separate runs still proceed at the
    same time, up to the capacity of the resources.

    Build a pathway from the last step backwards, because each step needs
    ``next_process`` to already exist.

    Parameters
    ----------
    env : simpy.Environment
        Simulation environment. ``env.now`` is minutes from the start.
    process_name : str
        Name recorded in the result files.
    resources_requested : list of BaseResource
        Resources requested in this order and held together for the service
        time. An empty list means the step needs no resource.
    service_time_params : dict
        ``{'distribution': name, 'params': {...}}``. ``name`` is
        ``'constant'``, ``'exponential'``, or ``'uniform'``. A constant or
        exponential time uses ``params['mean']`` in minutes. A uniform time
        uses ``params['min']`` and ``params['max']``.
    is_batched : bool, optional
        Wait for ``batch_size`` entities and serve them in one run. Default
        is ``False``.
    batch_size : int, optional
        Entities per run when ``is_batched`` is ``True``. Required then.
    next_process : Process, optional
        Where entities go after this step. ``None`` means they exit.

    Attributes
    ----------
    process_name : str
        Name recorded in the result files.
    resources_requested : list of BaseResource
        Resources held during the service time, in request order.
    service_time_params : dict
        Distribution used to sample the service time.
    is_batched : bool
        Whether a run waits for a full batch.
    batch_size : int or None
        Entities per batched run.
    next_process : Process or None
        Following step, or ``None`` when this step is the exit.
    completed : list of dict
        One record per finished run, including arrival, start, and finish.
    exited : list of dict
        Entities that left the pathway at this step, with their exit time.

    See Also
    --------
    Generator
    BaseResource
    """

    def __init__(self, env, process_name, resources_requested, service_time_params,
                 is_batched=False, batch_size=None, next_process=None):
        self.process_name = process_name
        self.resources_requested = list(resources_requested)
        self.service_time_params = service_time_params
        self.is_batched = is_batched
        self.batch_size = batch_size
        self.batch = []
        self.next_process = next_process
        self.completed = []
        self.exited = []
        self._arrival_time = {}
        self._waiting = None
        self._check_parameters()
        super().__init__(env, self._collect())

    def add_item(self, entity):
        """Accept one entity from a generator or from the previous process.

        Parameters
        ----------
        entity : Entity
            Person or specimen joining this step. Its arrival time is the
            current simulation minute.
        """
        # This function is used to add an entity to the batch. It also records the arrival time of the entity.
        self.batch.append(entity)
        self._arrival_time[id(entity)] = self.env.now
        # Check if waiting is more than the batch size, if yes then start the process.
        if self._waiting is not None and len(self.batch) >= self._batch_needed():
            waiting = self._waiting
            self._waiting = None
            waiting.succeed()

    def run_process(self, entities):
        """Request each resource in order, then hold them for the service time.

        This is a SimPy generator. Yield from it, or let the process do so
        when a batch is ready. Resources are released if the run is
        interrupted.

        Parameters
        ----------
        entities : list of Entity
            Entities served together in this run.
        """
        # Record the time when the resources are acquired.
        acquire_at = self.env.now
        acquired = []
        try:
            # Wait for the resources to be acquired.
            yield from self._request_resources(acquired)
            # Record the time when the process started.
            started = self.env.now
            # Sample the service time.
            service_time = self.sample_service_time()
            # Wait for the service time.
            yield self.env.timeout(service_time)
            # Record the time when the process finished.
            finished = self.env.now
        finally:
            # Release the resources.
            self._release_resources(acquired)
            # Record the time when the process finished.
            finished = self.env.now
        self._record(entities, acquire_at, started, service_time, acquired)
        # Send the entities to the next process.
        self._send_on(entities)

    def sample_service_time(self) -> float:
        """Draw this run's service duration, in minutes.

        The distribution is the one given as ``service_time_params``.

        Returns
        -------
        float
            Service duration in minutes, zero or greater.
        """
        
        distribution = self.service_time_params["distribution"]
        params = self.service_time_params["params"]
        if distribution == "constant":
            return _nonnegative(params.get("mean", params.get("duration")), "service time")
        if distribution == "exponential":
            mean = _nonnegative(params["mean"], "mean")
            if mean == 0:
                return 0.0
            return random.expovariate(1.0 / mean)
        if distribution == "uniform":
            low = _nonnegative(params["min"], "min")
            high = _nonnegative(params["max"], "max")
            if low > high:
                raise ValueError("uniform service time needs min <= max")
            return random.uniform(low, high)
        raise ValueError(
            "service distribution must be 'constant', 'exponential', or 'uniform' "
            f"(got {distribution!r})"
        )

    def _collect(self):
        """Start a run whenever enough entities are waiting."""
        # Loop until the batch is complete.
        while True:
            needed = self._batch_needed()
            # If batch size is less than needed, wait for the next entity.
            if len(self.batch) < needed:
                self._waiting = self.env.event()
                # Wait for the next entity.
                yield self._waiting
            # Once the batch is complete, start the process.
            entities = [self.batch.pop(0) for _ in range(needed)]
            self.env.process(self.run_process(entities))

    def _request_resources(self, acquired):
        # Loop through the resources requested.
        for resource in self.resources_requested:
            # Request the resource.
            usage = resource.request()
            # Record the resource and usage.
            acquired.append((resource, usage))
            yield usage

    def _release_resources(self, acquired):
        # Loop through the resources released.
        for resource, usage in reversed(acquired):
            granted = getattr(usage, "granted_at", None) is not None
            released = getattr(usage, "released_at", None) is not None
            # If the resource is granted and not released, release it.
            if granted and not released:
                resource.release(usage)

    def _record(self, entities, acquire_at, started, service_time, acquired):
        '''
        This function keeps a record of the start and end time of the process, this helps us calculate the waiting time and turnaround time
        '''
        self.completed.append({
            "process": self.process_name,
            "entities": list(entities),
            "arrived": [self._arrival_time[id(entity)] for entity in entities],
            "started": started,
            "finished": self.env.now,
            "service_time": service_time,
            "resource_wait": started - acquire_at,
            "resources": [
                {
                    "name": getattr(resource, "name", None),
                    "waiting_time": usage.waiting_time,
                    "holding_time": usage.holding_time,
                }
                for resource, usage in acquired
            ],
        })
        for entity in entities:
            self._arrival_time.pop(id(entity), None)

    def _send_on(self, entities):
        '''
        This function sends the entities to the next process.
        With no next process, each entity leaves the system and keeps its exit time.
        '''
        if self.next_process is None:
            # Record the exit time of the entities.
            exit_time = self.env.now
            # Loop through the entities and record the exit time.
            for entity in entities:
                entity.exit_time = exit_time
                self.exited.append({"entity": entity, "exit_time": exit_time})
            return
        # If there is a next process, add the entities to the next process.
        for entity in entities:
            self.next_process.add_item(entity)

    def _batch_needed(self) -> int:
        '''
        This function checks if the process is batched and returns the batch size if it is.
        '''
        if self.is_batched:
            return self.batch_size
        return 1

    def _check_parameters(self):
        '''
        This function checks the parameters of the process to make sure they are valid.
        '''
        if not isinstance(self.process_name, str) or not self.process_name:
            raise ValueError("process_name must be a non-empty string")
        if isinstance(self.is_batched, bool) is False:
            raise TypeError("is_batched must be a bool")
        if self.is_batched:
            if isinstance(self.batch_size, bool) or not isinstance(self.batch_size, int) or self.batch_size <= 0:
                raise ValueError("a batched process needs a positive integer batch_size")
        if not isinstance(self.service_time_params, dict):
            raise TypeError("service_time_params must be a dict")
        distribution = self.service_time_params.get("distribution")
        params = self.service_time_params.get("params")
        if distribution not in ("constant", "exponential", "uniform"):
            raise ValueError(
                "service distribution must be 'constant', 'exponential', or 'uniform' "
                f"(got {distribution!r})"
            )
        if not isinstance(params, dict):
            raise TypeError("service_time_params['params'] must be a dict")
        if distribution == "constant" and "mean" not in params and "duration" not in params:
            raise ValueError("constant service time needs params['mean']")
        if distribution == "exponential" and "mean" not in params:
            raise ValueError("exponential service time needs params['mean']")
        if distribution == "uniform" and ("min" not in params or "max" not in params):
            raise ValueError("uniform service time needs params['min'] and params['max']")
        if self.next_process is not None and not hasattr(self.next_process, "add_item"):
            raise TypeError("next_process must accept entities through add_item")


def _nonnegative(value, label: str) -> float:
    '''
    This function checks if the value is a number and is non-negative.
    '''
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{label} must be a number")
    # If the value is less than 0, raise an error.
    if value < 0:
        raise ValueError(f"{label} must be zero or positive")
    return float(value)
