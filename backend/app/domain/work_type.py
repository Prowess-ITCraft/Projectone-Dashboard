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

# Words that do not say an existing setup for one module type. A NAS order sells "one time data migration" and "files
# and folders migration" as part of setting up the new NAS, so "migration" means new work there.
NEW_WORK_WORDS = {"nas": ("migration",)}


def _words_pattern(words: Iterable[str]) -> re.Pattern[str]:
    return re.compile(rf"\b({'|'.join(map(re.escape, words))})\b", re.IGNORECASE)


_EXISTING = _words_pattern(EXISTING_SETUP_WORDS)
_EXISTING_BY_MODULE = {
    module_type: _words_pattern(w for w in EXISTING_SETUP_WORDS if w not in left_out)
    for module_type, left_out in NEW_WORK_WORDS.items()
}


def existing_setup_matches(
    lines: Iterable[tuple[int | None, list[str]]], module_type: str | None = None
) -> list[LineMatch]:
    """The lines, each given as (number, texts), that suggest an existing setup. None means a new installation. The
    module type, when known, leaves out the words that mean new work for that type."""
    return line_matches(_EXISTING_BY_MODULE.get(module_type or "", _EXISTING), lines)


def overall(work_types: Iterable[str]) -> str | None:
    """One word for a project from the work types of its modules: all new, all existing, mixed, or None for none."""
    found = set(work_types)
    if not found:
        return None
    return found.pop() if len(found) == 1 else MIXED
