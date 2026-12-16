"""New installation or existing setup, decided per module from that module's own order lines (ADR 0012). Pure
functions."""

import re
from collections.abc import Iterable

from app.domain.draft_options import LineMatch, line_matches

NEW, EXISTING, MIXED = "new", "existing", "mixed"

# The one list of words that say the work is on something the customer already has. Whole words, any case.
# "upgrade" is left out on purpose.
EXISTING_SETUP_WORDS = (
    "reconfiguration",
    "re-configuration",
    "reconfigure",
    "re-configure",
    "restructuring",
    "re-installation",
    "reinstall",
    "migration",
    "existing",
)

_EXISTING = re.compile(rf"\b({'|'.join(map(re.escape, EXISTING_SETUP_WORDS))})\b", re.IGNORECASE)


def existing_setup_matches(lines: Iterable[tuple[int | None, list[str]]]) -> list[LineMatch]:
    """The lines, each given as (number, texts), that suggest an existing setup. None means a new installation."""
    return line_matches(_EXISTING, lines)


def overall(work_types: Iterable[str]) -> str | None:
    """One word for a project from the work types of its modules: all new, all existing, mixed, or None for none."""
    found = set(work_types)
    if not found:
        return None
    return found.pop() if len(found) == 1 else MIXED
