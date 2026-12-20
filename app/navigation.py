"""Application areas and the roles that may open them (docs/requirements.md §2.2 RBAC matrix).

The navigation reads this table. Each area has its own page module with its own role check
(app/routes/*_pages.py); tests/integration/test_pages.py checks that every role opens exactly the
areas this table links, so a role never sees a link to an area that would refuse it.
"""

from dataclasses import dataclass

from app.models import Role


@dataclass(frozen=True)
class Area:
    path: str
    title: str
    roles: frozenset[Role]
    description: str


AREAS = (
    Area(
        "/patients",
        "Patients",
        frozenset({Role.RECEPTIONIST, Role.ADMINISTRATOR}),
        "Register, search, edit and deactivate patients.",
    ),
    Area(
        "/doctors",
        "Doctors",
        frozenset({Role.ADMINISTRATOR}),
        "Register, update and deactivate doctors.",
    ),
    Area(
        "/appointments",
        "Appointments",
        frozenset({Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR}),
        "Schedule, view, update and cancel appointments.",
    ),
    Area(
        "/records",
        "Medical records",
        frozenset({Role.DOCTOR}),
        "Record consultations, read medical histories and export authorised data.",
    ),
    Area(
        "/staff",
        "Staff accounts",
        frozenset({Role.ADMINISTRATOR}),
        "Create and deactivate staff accounts.",
    ),
)


def areas_for(role: Role) -> list[Area]:
    """Return the areas the role may open, in navigation order."""
    return [area for area in AREAS if role in area.roles]
