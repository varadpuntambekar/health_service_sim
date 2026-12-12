"""Entities a generator can create and send into a pathway."""


class Entity:
    """One person or specimen moving through the simulation.

    ``id`` is the identifier stored in the results. ``arrival_time`` is the
    simulation minute the generator created it. ``exit_time`` stays empty
    until a process with no next step lets it leave.
    """

    def __init__(self, id, arrival_time=None, **properties):
        self.id = id
        self.arrival_time = arrival_time
        self.exit_time = None
        for name, value in properties.items():
            setattr(self, name, value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.id})"


class Patient(Entity):
    """A patient. Create one directly, or pass this class to a generator."""

    def __init__(self, id, arrival_time=None, **properties):
        super().__init__(id, arrival_time, **properties)


class CytoSlide(Entity):
    """A cytology slide.

    ``is_pap`` marks a Pap smear. ``is_positive`` marks an abnormal result.
    A generator can pass either value in ``entity_properties``.
    """

    def __init__(self, id, arrival_time=None, is_pap=False, is_positive=False, **properties):
        super().__init__(id, arrival_time, **properties)
        self.is_pap = is_pap
        self.is_positive = is_positive

    def __repr__(self) -> str:
        return f"Slide({self.id}, pap={self.is_pap}, positive={self.is_positive})"
