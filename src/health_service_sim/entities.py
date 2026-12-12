"""Entities a generator can create and send into a pathway."""


class Entity:
    """One person or specimen moving through the simulation.

    A :class:`Generator` constructs entities and can pass extra fields as
    keyword arguments. ``exit_time`` stays empty until a process with no next
    step lets the entity leave.

    Parameters
    ----------
    id : int or str
        Identifier stored in the result files.
    arrival_time : float, optional
        Simulation minute the entity was created. ``None`` until a generator
        sets it.
    **properties
        Extra fields stored as attributes, for example ``is_positive``.

    Attributes
    ----------
    id : int or str
        Identifier stored in the result files.
    arrival_time : float or None
        Simulation minute the entity was created.
    exit_time : float or None
        Simulation minute the entity left the pathway. ``None`` while it is
        still inside.

    See Also
    --------
    Patient
    CytoSlide
    Generator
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
    """A patient moving through a pathway.

    Create one directly, or pass this class to a :class:`Generator` as
    ``entity_class``.

    Parameters
    ----------
    id : int or str
        Identifier stored in the result files.
    arrival_time : float, optional
        Simulation minute the patient was created.
    **properties
        Extra fields stored as attributes.

    See Also
    --------
    Entity
    Generator
    """

    def __init__(self, id, arrival_time=None, **properties):
        super().__init__(id, arrival_time, **properties)


class CytoSlide(Entity):
    """A cytology slide.

    Pass this class to a :class:`Generator` as ``entity_class``. A generator
    can also set ``is_pap`` and ``is_positive`` through ``entity_properties``.

    Parameters
    ----------
    id : int or str
        Identifier stored in the result files.
    arrival_time : float, optional
        Simulation minute the slide was created.
    is_pap : bool, optional
        ``True`` when the slide is a Pap smear. Default is ``False``.
    is_positive : bool, optional
        ``True`` when the result is abnormal. Default is ``False``.
    **properties
        Extra fields stored as attributes.

    Attributes
    ----------
    is_pap : bool
        Whether the slide is a Pap smear.
    is_positive : bool
        Whether the result is abnormal.

    See Also
    --------
    Entity
    Generator
    """

    def __init__(self, id, arrival_time=None, is_pap=False, is_positive=False, **properties):
        super().__init__(id, arrival_time, **properties)
        self.is_pap = is_pap
        self.is_positive = is_positive

    def __repr__(self) -> str:
        return f"Slide({self.id}, pap={self.is_pap}, positive={self.is_positive})"
