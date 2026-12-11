"""The choices the Admin makes when generating a checklist draft, taken from SOP step params. Pure functions.

"when": {"option": "hyper_v"}   the step is copied into a draft only when that option was chosen Yes
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

HYPER_V = "hyper_v"

# whole words only, so VMware and DVM do not match
_HYPER_V_WORDS = re.compile(r"\b(vms?|hyper[\s-]?v)\b", re.IGNORECASE)

SNIPPET_LENGTH = 60
_CUT = "..."


@dataclass(frozen=True)
class HyperVMatch:
    """A line that suggests Hyper-V: its number, the word found and the text around that word."""

    line: int | None
    word: str
    snippet: str


def option_of(params: dict[str, Any]) -> str | None:
    """The option a step depends on, or None for a step that is always included."""
    if "when" not in params:
        return None
    when = params["when"]
    # a condition that cannot be read leaves the step out rather than adding it to every draft
    return str(when.get("option") or "") if isinstance(when, dict) else ""


def included(params: dict[str, Any], options: dict[str, bool]) -> bool:
    option = option_of(params)
    return option is None or options.get(option) is True


def _snippet(text: str, start: int, end: int) -> str:
    """At most SNIPPET_LENGTH characters of `text` with the word at start:end in them, "..." where text was cut."""
    if len(text) <= SNIPPET_LENGTH:
        return text
    width = SNIPPET_LENGTH - 2 * len(_CUT)
    first = max(0, min(start - (width - (end - start)) // 2, len(text) - width))
    shown = text[first : first + width].strip()
    return f"{_CUT if first else ''}{shown}{_CUT if first + width < len(text) else ''}"


def _first_match(number: int | None, texts: Iterable[str]) -> HyperVMatch | None:
    for text in texts:
        plain = " ".join(text.split())
        found = _HYPER_V_WORDS.search(plain)
        if found:
            word = found.group(1).lower()
            usual = {"vm": "VM", "vms": "VMs"}.get(word, "Hyper-V")
            return HyperVMatch(number, usual, _snippet(plain, *found.span(1)))
    return None


def hyper_v_matches(lines: Iterable[tuple[int | None, list[str]]]) -> list[HyperVMatch]:
    """The lines, each given as (number, texts), that suggest Hyper-V: one match per line, in the order given."""
    matches = (_first_match(number, texts) for number, texts in lines)
    return [match for match in matches if match]
