"""Discrete-event simulation of healthcare pathways.

Build a pathway from :class:`Process`, :class:`HumanResource`,
:class:`Equipment`, and :class:`Generator`, then start it with :func:`run`.
The returned :class:`Results` writes the CSV files and the KPI report.
"""

from health_service_sim.entities import CytoSlide, Entity, Patient
from health_service_sim.generator import Generator
from health_service_sim.process import Process
from health_service_sim.resources import (
    BaseResource,
    Equipment,
    HumanResource,
    ResourceRequest,
    Schedule,
    TimeSlot,
)
from health_service_sim.results import KpiReport, Results
from health_service_sim.runner import Setup, run

__version__ = "0.2.0"

__all__ = [
    "BaseResource",
    "CytoSlide",
    "Entity",
    "Equipment",
    "Generator",
    "HumanResource",
    "KpiReport",
    "Patient",
    "Process",
    "ResourceRequest",
    "Results",
    "Schedule",
    "Setup",
    "TimeSlot",
    "run",
]
