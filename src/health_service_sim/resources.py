"""Float-capacity resources. A human resource can be requested only on shift."""

from datetime import datetime, time, timedelta

from simpy import Environment, Event


class _ShiftWindow:
    """Open-or-next questions shared by one timeslot and a shift of several.

    Subclasses implement ``minutes_until_open``. Whether the window contains a
    datetime, and the datetime it next opens, both come from that one answer.
    """

    def minutes_until_open(self, dt: datetime) -> float:
        """Minutes until this window next contains ``dt``.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        float
            Zero when ``dt`` is already inside the window.
        """
        raise NotImplementedError

    def is_available_at(self, dt: datetime) -> bool:
        """Whether ``dt`` is inside this window.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        bool
            ``True`` when the window is open at ``dt``.
        """
        # Boolean expression which tells if the window is open or not
        return self.minutes_until_open(dt) == 0.0

    def get_next_available_time(self, dt: datetime) -> datetime:
        """Next time this window is open.

        Parameters
        ----------
        dt : datetime
            Clock time to start from.

        Returns
        -------
        datetime
            ``dt`` when the window is already open, otherwise the next opening.
        """
        # Datetime object that tells how much time is left for the next window to open
        return dt + timedelta(minutes=self.minutes_until_open(dt))


class TimeSlot(_ShiftWindow):
    """One interval of a shift, on the given weekdays.

    The interval is half-open: ``start_time`` is included and ``end_time`` is
    not. A start later than the end crosses midnight, so Monday 22:00–06:00
    covers Monday evening and Tuesday up to 06:00. Several time slots
    together form a :class:`Schedule`, for example weekdays 09:00–17:00 and
    Saturday 09:00–13:00.

    A slot cannot start and end at the same clock time. A round-the-clock
    day uses ``datetime.time.min`` through ``datetime.time.max``.

    Parameters
    ----------
    start_time : datetime.time
        Clock time when the interval opens.
    end_time : datetime.time
        Clock time when the interval closes. Must differ from ``start_time``.
    days_of_week : list of int, optional
        Weekdays the interval applies, ``0`` for Monday through ``6`` for
        Sunday. Default is every day.

    Attributes
    ----------
    start_time : datetime.time
        Opening clock time.
    end_time : datetime.time
        Closing clock time.
    days_of_week : list of int
        Weekdays, sorted and without duplicates.

    See Also
    --------
    Schedule
    HumanResource
    """

    def __init__(
        self,
        start_time: time,
        end_time: time,
        days_of_week: list[int] | None = None,
    ):
        # Error handling for the start and end times
        if not isinstance(start_time, time) or not isinstance(end_time, time):
            raise TypeError("start_time and end_time must be datetime.time values")
        if start_time == end_time:
            raise ValueError("a timeslot must start and end at different times")
        # Error handling for the days of the week
        days = list(range(7) if days_of_week is None else days_of_week)
        if not days or any(_invalid_weekday(day) for day in days):
            raise ValueError(
                "days_of_week must list days from 0 (Monday) to 6 (Sunday)"
            )
        self.start_time = start_time
        self.end_time = end_time
        self.days_of_week = sorted(set(days))

    def minutes_until_open(self, dt: datetime) -> float:
        """Minutes until this slot next contains ``dt``.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        float
            Zero when the slot already contains ``dt``.
        """
        
        # Boolean expression which tells if the slot contains the datetime
        if self._contains(dt):
            return 0.0
        return _minutes_between(dt, self._next_opening(dt))

    def minutes_until_end(self, dt: datetime) -> float:
        """Minutes until this slot no longer contains ``dt``.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        float
            Zero when the slot does not contain ``dt``.
        """
        # Boolean expression which tells if the slot does not contain the datetime
        if not self._contains(dt):
            return 0.0
        return _minutes_between(dt, self._end_datetime(dt))

    def _contains(self, dt: datetime) -> bool:
        now = _clock_minutes(dt.time())
        start = _clock_minutes(self.start_time)
        end = _clock_minutes(self.end_time)
        weekday = dt.weekday()
        # Check if end time is greater than start time
        if start < end:
            # If start time is less than end time, then check if the datetime is in the days of the week and the start time is less than the now time and the end time is greater than the now time
            return weekday in self.days_of_week and start <= now < end
        # if current time is greater than start time and the datetime is in the days of the week
        if now >= start and weekday in self.days_of_week:
            return True
        # previous day is the day before the current day
        previous_day = (weekday - 1) % 7
        # check if the previous day is in the days of the week and the current time is less than the end time
        return now < end and previous_day in self.days_of_week

    def _next_opening(self, dt: datetime) -> datetime:
        '''
        This function is used to find the next opening time for a given datetime
        '''
        
        # Loop through the next 7 days
        for days_ahead in range(8):
            # Get the day of the week for the next day
            day = dt.date() + timedelta(days=days_ahead)
            # If the day of the week is not in the days of the week, then continue
            if day.weekday() not in self.days_of_week:
                continue
            # Get the opening time for the next day
            opening = datetime.combine(day, self.start_time, tzinfo=dt.tzinfo)
            # If the opening time is greater than or equal to the given datetime, then return the opening time
            if opening >= dt:
                return opening
        raise RuntimeError(f"{self} has no opening within 7 days of {dt}")

    def _end_datetime(self, dt: datetime) -> datetime:
        '''
        This function is used to find the end datetime for a given datetime
        Datetime functions are used to convert datetime objects into human readable terms such as hours, minutes, days of the week, months of the year etc. 
        '''
        start = _clock_minutes(self.start_time)
        end = _clock_minutes(self.end_time)
        now = _clock_minutes(dt.time())
        
        # Check if the start time is less than the end time or the current time is less than the end time
        if start < end or now < end:
            # Get the day of the week for the current datetime
            day = dt.date()
        else:
            # Get the day of the week for the next day
            day = dt.date() + timedelta(days=1)
        # Return the end datetime
        return datetime.combine(day, self.end_time, tzinfo=dt.tzinfo)

    def __repr__(self) -> str:
        names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        days = ", ".join(names[day] for day in self.days_of_week)
        window = f"{self.start_time.strftime('%H:%M')}-{self.end_time.strftime('%H:%M')}"
        # Return the representation of the timeslot i.e. the time window and the days of the week
        return f"TimeSlot({window}, {days})"


class Schedule(_ShiftWindow):
    """A shift: every timeslot during which a human resource can be requested.

    The person is available when the clock falls inside any one timeslot.
    Add slots with :meth:`add_time_slot` or pass them to the constructor.

    Parameters
    ----------
    name : str
        Name of the shift, stored for display.
    time_slots : list of TimeSlot, optional
        Intervals that already belong to the shift. Default is none.

    Attributes
    ----------
    name : str
        Name of the shift.
    time_slots : list of TimeSlot
        Intervals during which the shift is open.

    See Also
    --------
    TimeSlot
    HumanResource
    """

    def __init__(self, name: str, time_slots: list[TimeSlot] | None = None):
        self.name = name
        self.time_slots = [] if time_slots is None else list(time_slots)
        if any(not isinstance(slot, TimeSlot) for slot in self.time_slots):
            raise TypeError("time_slots must contain TimeSlot objects")

    def add_time_slot(
        self,
        start_time: time,
        end_time: time,
        days_of_week: list[int] | None = None,
    ) -> TimeSlot:
        """Append a timeslot and return it.

        Parameters
        ----------
        start_time : datetime.time
            Clock time when the interval opens.
        end_time : datetime.time
            Clock time when the interval closes.
        days_of_week : list of int, optional
            Weekdays the interval applies, ``0`` for Monday through ``6``
            for Sunday. Default is every day.

        Returns
        -------
        TimeSlot
            The slot that was added.
        """
        slot = TimeSlot(start_time, end_time, days_of_week)
        self.time_slots.append(slot)
        return slot

    # Some functions in the Schedule class are repeated as one schedule can contain multiple timeslots
    def minutes_until_open(self, dt: datetime) -> float:
        """Minutes until the next timeslot.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        float
            Zero when one timeslot is already open.
        """
        # If the schedule has no timeslots, then raise an error
        if not self.time_slots:
            raise ValueError(f"schedule {self.name!r} has no timeslots")
        # Return the minimum minutes until the next timeslot is open
        return min(slot.minutes_until_open(dt) for slot in self.time_slots)

    def minutes_until_closed(self, dt: datetime) -> float:
        """Minutes until every timeslot containing ``dt`` has ended.

        Parameters
        ----------
        dt : datetime
            Clock time to test.

        Returns
        -------
        float
            Zero when no timeslot contains ``dt``.
        """
        # Calculate the remaining minutes until every timeslot containing the given datetime has ended
        remaining = [
            wait
            for slot in self.time_slots
            if (wait := slot.minutes_until_end(dt)) > 0
        ]
        # Return the maximum remaining minutes
        return max(remaining, default=0.0)

    def __repr__(self) -> str:
        slots = "\n  ".join(str(slot) for slot in self.time_slots)
        return f"Schedule({self.name!r})\n  {slots}"


class ResourceRequest(Event):
    """A request for part of a resource's capacity.

    :meth:`BaseResource.request` returns one of these. Yield it to wait until
    the capacity is granted. ``waiting_time`` is the minutes from the request
    to the grant. ``holding_time`` is the minutes from the grant until
    release, or until now if the request is still held.

    Parameters
    ----------
    resource : BaseResource
        Pool this request draws from.
    amount : float
        Capacity requested. Must be positive and no greater than the pool.

    Attributes
    ----------
    resource : BaseResource
        Pool this request draws from.
    amount : float
        Capacity requested.
    requested_at : float
        Simulation minute the request was made.
    granted_at : float or None
        Simulation minute the capacity was granted. ``None`` while queued.
    released_at : float or None
        Simulation minute the capacity was returned. ``None`` while held.

    See Also
    --------
    BaseResource
    """

    def __init__(self, resource: "BaseResource", amount: float):
        super().__init__(resource.env)
        self.resource = resource
        self.amount = amount
        self.requested_at = resource.env.now
        self.granted_at: float | None = None
        self.released_at: float | None = None

    @property
    def waiting_time(self) -> float:
        """Minutes from the request until capacity was granted.

        This is how long the request waited for the resource. It is separate
        from the time an entity spends at a process. A request that has not
        been granted yet is measured up to the current simulation minute.

        Returns
        -------
        float
            Minutes spent waiting for a grant.
        """
        # If the request has not been granted, then return the current time
        granted = self.env.now if self.granted_at is None else self.granted_at
        return granted - self.requested_at

    @property
    def holding_time(self) -> float | None:
        """Minutes the capacity has been held since it was granted.

        The resource can be granted before the process starts, when the
        process is still waiting for another resource. A request that has
        not been granted returns ``None``. A request that is still held is
        measured up to the current simulation minute.

        Returns
        -------
        float or None
            Minutes held, or ``None`` before the grant.
        """
        if self.granted_at is None:
            return None
        released = self.env.now if self.released_at is None else self.released_at
        return released - self.granted_at


class BaseResource:
    """A pool of capacity that processes request and release.

    ``capacity`` is a float, so a pool can represent a fraction of a person
    or a machine. :meth:`request` returns a :class:`ResourceRequest` that
    succeeds when that amount is free. :meth:`release` gives the amount back
    and records how long it was held. Requests are granted in the order they
    were made.

    :class:`HumanResource` and :class:`Equipment` specialise this pool.
    A resource with no shift, including this class, can be requested at any
    time of day.

    Parameters
    ----------
    env : simpy.Environment
        Simulation environment. ``env.now`` is minutes from the start.
    capacity : float
        Total capacity. Must be positive.
    name : str, optional
        Name recorded in the resource-usage file. Default is ``'BaseResource'``.

    Attributes
    ----------
    env : simpy.Environment
        Simulation environment.
    name : str
        Name recorded in the resource-usage file.
    usage_log : list of dict
        Completed holds. Each dict has ``amount``, ``granted_at``, and
        ``released_at``, in simulation minutes. ``capacity``, ``in_use``,
        ``available``, and ``queue`` are properties.

    See Also
    --------
    HumanResource
    Equipment
    ResourceRequest
    """

    def __init__(self, env: Environment, capacity: float, name: str = "BaseResource"):
        self.env = env
        self.name = name
        self._capacity = _positive_amount(capacity, "capacity")
        self._in_use = 0.0
        self._queue: list[ResourceRequest] = []
        # Grants not yet released, and completed holds used for utilisation.
        self._held: list[ResourceRequest] = []
        self.usage_log: list[dict] = []

    @property
    def capacity(self) -> float:
        """Total capacity of the pool.

        Returns
        -------
        float
            Capacity set when the resource was created.
        """
        return self._capacity

    @property
    def in_use(self) -> float:
        """Capacity currently held.

        Returns
        -------
        float
            Sum of the amounts of granted requests that have not been released.
        """
        return self._in_use

    @property
    def available(self) -> float:
        """Capacity that can still be granted.

        Returns
        -------
        float
            ``capacity`` minus ``in_use``.
        """
        return self._capacity - self._in_use

    @property
    def queue(self) -> tuple[ResourceRequest, ...]:
        """Requests waiting for capacity, oldest first.

        Returns
        -------
        tuple of ResourceRequest
            Requests that have not been granted.
        """
        return tuple(self._queue)

    def request(self, amount: float = 1.0) -> ResourceRequest:
        """Ask for ``amount`` of the capacity.

        Yield the returned request to wait until it is granted. Requests are
        granted in the order they were made, and only when that amount is free.

        Parameters
        ----------
        amount : float, optional
            Capacity to reserve. Default is ``1``. Must be positive and no
            greater than ``capacity``.

        Returns
        -------
        ResourceRequest
            The request. It has already succeeded when the amount was free.
        """
        # Create a new ResourceRequest object with the given amount
        usage = ResourceRequest(self, self._checked_amount(amount))
        # Add the usage to the queue
        self._queue.append(usage)
        # Try to grant the request
        self._try_grant()
        return usage

    def release(self, usage: ResourceRequest) -> ResourceRequest:
        """Return the capacity held by ``usage``.

        Parameters
        ----------
        usage : ResourceRequest
            A request this resource has granted and not yet released.

        Returns
        -------
        ResourceRequest
            The same request, with ``released_at`` set to the current minute.
        """
        # Error handling for the request
        if usage.resource is not self:
            raise ValueError("request belongs to a different resource")
        if usage.granted_at is None:
            raise RuntimeError("cannot release a request that has not been granted")
        if usage.released_at is not None:
            raise RuntimeError("request has already been released")
        # Set the released at time to the current time
        usage.released_at = self.env.now
        # Decrease the in use capacity by the amount of the request
        self._in_use -= usage.amount
        self._held.remove(usage)
        self._record_usage(usage.amount, usage.granted_at, usage.released_at)
        # Try to release the request
        self._try_grant()
        return usage

    def _checked_amount(self, amount: float) -> float:
        '''
        This function is used to check the amount of the request
        '''
        # Check if the amount is positive
        amount = _positive_amount(amount, "amount")
        # Check if the amount is greater than the capacity
        if amount > self._capacity:
            raise ValueError("amount must be no greater than capacity")
        # Return the amount
        return amount

    def _can_grant(self, amount: float) -> bool:
        '''
        This function is used to check if the amount of the request can be granted
        '''
        # Check if the amount is less than or equal to the available capacity
        return amount <= self.available

    def _try_grant(self) -> None:
        '''
        This function is used to try to grant the request
        '''
        # Loop through the queue
        while self._queue and self._can_grant(self._queue[0].amount):
            # Get the first request in the queue
            usage = self._queue.pop(0)
            # Increase the in use capacity by the amount of the request
            self._in_use += usage.amount
            usage.granted_at = self.env.now
            self._held.append(usage)
            usage.succeed()

    def occupancy(self) -> list[dict]:
        """Capacity held from each grant until its release.

        Returns
        -------
        list of dict
            Completed holds, then holds that are still open. Each dict has
            ``amount``, ``granted_at``, and ``released_at``. An open hold has
            ``released_at`` ``None``.
        """
        intervals = [dict(item) for item in self.usage_log]
        for usage in self._held:
            if usage.granted_at is not None and usage.released_at is None:
                intervals.append({
                    "amount": float(usage.amount),
                    "granted_at": usage.granted_at,
                    "released_at": None,
                })
        return intervals

    def _record_usage(self, amount: float, granted_at: float, released_at: float):
        self.usage_log.append({
            "amount": float(amount),
            "granted_at": granted_at,
            "released_at": released_at,
        })

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.name!r}, capacity={self.capacity})"


class HumanResource(BaseResource):
    """A person who can be requested only during their shift.

    ``schedule`` is that shift. It can hold several timeslots, and the person
    is available when the simulation clock falls inside any one of them.
    A request made outside the shift waits until the next timeslot and until
    the capacity is free. A request already granted stays held until release.

    Parameters
    ----------
    env : simpy.Environment
        Simulation environment. ``env.now`` is minutes from the start.
    capacity : float
        How many of this role can be with an entity at once. A value such as
        ``2.5`` is allowed.
    simulation_start_datetime : datetime
        Date and time of simulation minute 0. Pass the same value given to
        :func:`health_service_sim.runner.run`.
    schedule : Schedule
        Shift during which requests can be granted. It needs at least one
        :class:`TimeSlot`.
    name : str, optional
        Name recorded in the resource-usage file. Default is
        ``'HumanResource'``.

    Attributes
    ----------
    simulation_start_datetime : datetime
        Date and time of simulation minute 0.
    schedule : Schedule
        Shift during which requests can be granted.

    See Also
    --------
    Schedule
    TimeSlot
    BaseResource
    """

    def __init__(
        self,
        env: Environment,
        capacity: float,
        simulation_start_datetime: datetime,
        schedule: Schedule,
        name: str = "HumanResource",
    ):
        super().__init__(env, capacity, name)
        if not isinstance(simulation_start_datetime, datetime):
            raise TypeError("simulation_start_datetime must be a datetime")
        if not isinstance(schedule, Schedule):
            raise TypeError("schedule must be a Schedule")
        if not schedule.time_slots:
            raise ValueError("a human resource needs a shift with at least one timeslot")
        self.simulation_start_datetime = simulation_start_datetime
        self.schedule = schedule
        self.env.process(self._follow_shift())

    def on_shift(self) -> bool:
        """Whether the current simulation time is inside the shift.

        Returns
        -------
        bool
            ``True`` when a request can be granted now, subject to capacity.
        """
        return self.schedule.is_available_at(self._clock())

    def _can_grant(self, amount: float) -> bool:
        return self.on_shift() and super()._can_grant(amount)

    def _clock(self) -> datetime:
        '''
        This function is used to get the current datetime
        '''
        return self.simulation_start_datetime + timedelta(minutes=self.env.now)

    def _follow_shift(self):
        """Grant queued requests at each opening, and wake again at each close."""
        # Loop through the clock
        while True:
            # Get the current datetime
            now = self._clock()
            # If the current datetime is available in the schedule, then grant the request
            if self.schedule.is_available_at(now):
                # Grant the request
                self._try_grant()
                # Get the delay until the schedule is closed
                delay = self.schedule.minutes_until_closed(now)
            # If the current datetime is not available in the schedule, then get the delay until the schedule is opened
            else:
                # Get the delay until the schedule is opened
                delay = self.schedule.minutes_until_open(now)
            # If the delay is less than or equal to 0, then raise an error
            if delay <= 0:
                raise RuntimeError("shift boundary did not move the clock")
            # Wait for the delay
            yield self.env.timeout(delay)

    def __repr__(self) -> str:
        state = "on shift" if self.on_shift() else "off shift"
        return (
            f"HumanResource({self.name!r}, capacity={self.capacity}, "
            f"shift={self.schedule.name!r}, {state})"
        )


class Equipment(BaseResource):
    """A machine that starts a run only when a full batch is waiting.

    ``capacity`` is the number of batches that can run at the same time.
    ``batch_size`` is the number of requests required to start one batch.
    One request is one item. The machine stays occupied until every item in
    that batch has been released, and a short queue is not granted.

    Parameters
    ----------
    env : simpy.Environment
        Simulation environment. ``env.now`` is minutes from the start.
    capacity : int
        How many batches can run at the same time. Must be a positive integer.
    batch_size : int, optional
        Items required to start one batch. Default is ``1``.
    name : str, optional
        Name recorded in the resource-usage file. Default is ``'Equipment'``.

    Attributes
    ----------
    batch_size : int
        Items required to start one batch. ``capacity`` is the number of
        batches that can run at the same time.

    See Also
    --------
    BaseResource
    Process
    """

    def __init__(
        self,
        env: Environment,
        capacity: int,
        batch_size: int = 1,
        name: str = "Equipment",
    ):
        super().__init__(env, _positive_int(capacity, "capacity"), name)
        self.batch_size = _positive_int(batch_size, "batch_size")
        self._batch_members: dict[ResourceRequest, list[ResourceRequest]] = {}

    @property
    def capacity(self) -> int:
        """Batches that can run at the same time.

        Returns
        -------
        int
            Capacity set when the machine was created.
        """
        return int(self._capacity)

    def request(self, amount: float = 1) -> ResourceRequest:
        """Queue one item.

        The request is granted when a full batch can start. ``amount`` must
        be ``1``. Set ``batch_size`` on the machine to change how many items
        start a batch.

        Parameters
        ----------
        amount : float, optional
            Must be ``1``. Default is ``1``.

        Returns
        -------
        ResourceRequest
            The queued item.
        """
        if amount != 1:
            raise ValueError("an equipment request is one item; set batch_size on the machine")
        return super().request(1)

    def release(self, usage: ResourceRequest) -> ResourceRequest:
        """Release one item.

        The machine stays occupied until every item in that batch has been
        released.

        Parameters
        ----------
        usage : ResourceRequest
            One granted item from this machine.

        Returns
        -------
        ResourceRequest
            The same request, with ``released_at`` set.
        """
        # Error handling for the request
        if usage.resource is not self:
            raise ValueError("request belongs to a different resource")
        if usage.granted_at is None:
            raise RuntimeError("cannot release a request that has not been granted")
        if usage.released_at is not None:
            raise RuntimeError("request has already been released")
        # Set the released at time to the current time
        usage.released_at = self.env.now
        # Get the batch members
        batch = self._batch_members.pop(usage)
        # Check if all the members in the batch have been released
        if all(member.released_at is not None for member in batch):
            # One batch occupies one unit until the last item is released.
            self._in_use -= 1
            released = max(member.released_at for member in batch)
            self._record_usage(1.0, batch[0].granted_at, released)
            for member in batch:
                self._held.remove(member)
            # Try to grant the request
            self._try_grant()
        return usage

    def _try_grant(self) -> None:
        '''
        This function is used to try to grant the request
        '''
        # Loop through the queue
        while len(self._queue) >= self.batch_size and self._in_use < self._capacity:
            # Get the batch
            batch = [self._queue.pop(0) for _ in range(self.batch_size)]
            # Increase the in use capacity by 1
            self._in_use += 1
            # Get the current time
            now = self.env.now
            # Loop through the batch
            for usage in batch:
                # Set the batch members
                self._batch_members[usage] = batch
                # Set the granted at time to the current time
                usage.granted_at = now
                self._held.append(usage)
                # Succeed the request
                usage.succeed()

    def occupancy(self) -> list[dict]:
        """One interval per batch.

        A batch uses one unit of capacity from the grant until the last item
        in that batch is released.

        Returns
        -------
        list of dict
            Completed batches, then batches that are still running. Each dict
            has ``amount`` ``1.0``, ``granted_at``, and ``released_at``.
        """
        intervals = [dict(item) for item in self.usage_log]
        seen = set()
        for usage in self._held:
            batch = self._batch_members.get(usage)
            if batch is None or id(batch) in seen:
                continue
            seen.add(id(batch))
            if any(member.released_at is None for member in batch):
                intervals.append({
                    "amount": 1.0,
                    "granted_at": batch[0].granted_at,
                    "released_at": None,
                })
        return intervals

    def __repr__(self) -> str:
        return (
            f"Equipment({self.name!r}, capacity={self.capacity}, "
            f"batch_size={self.batch_size})"
        )


# Helper functions to perform calculations between two datetimes and convert time objects to easily readable formats
# So that the user can easily understand the time in minutes
def _minutes_between(start: datetime, end: datetime) -> float:
    '''
    This function is used to calculate the minutes between two datetimes
    '''
    return (end - start).total_seconds() / 60


def _clock_minutes(value: time) -> float:
    '''
    This function is used to convert a time object to minutes
    '''
    return (
        value.hour * 60
        + value.minute
        + value.second / 60
        + value.microsecond / 60_000_000
    )


def _invalid_weekday(day: object) -> bool:
    '''
    This function is used to check if the day is a valid weekday
    '''
    # Check if the day is a boolean, an integer or not in the range of 0 to 6
    return isinstance(day, bool) or not isinstance(day, int) or day not in range(7)


def _positive_int(value: int, label: str) -> int:
    '''
    This function is used to check if the value is a positive integer
    '''
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{label} must be an integer")
    if value <= 0:
        raise ValueError(f"{label} must be positive")
    return value


def _positive_amount(value: float, label: str) -> float:
    '''
    This function is used to check if the amount is a positive number
    '''
    # Check if the amount is a boolean or not a number
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{label} must be a number")
    # Check if the amount is less than or equal to 0
    if value <= 0:
        raise ValueError(f"{label} must be positive")
    return float(value)

