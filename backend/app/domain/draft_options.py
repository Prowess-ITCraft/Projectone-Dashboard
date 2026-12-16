"""The choices the Admin makes when generating a checklist draft, taken from SOP step params. Pure functions.

"when": {"option": "hyper_v"}   the step is copied into a draft only when that option was chosen Yes
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

HYPER_V = "hyper_v"

# whole words only, so VMware and DVM do not match
_HYPER_V_WORDS = re.compile(r"\b(vms?|hyper[\s-]?v)\b", re.IGNORECASE)

SNIPPET_LENGTH = 60
_CUT = "..."


@dataclass(frozen=True)
class LineMatch:
    """A line that suggests a choice: its number, the word found and the text around that word."""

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


def line_matches(pattern: re.Pattern[str], lines: Iterable[tuple[int | None, list[str]]]) -> list[LineMatch]:
    """The lines, each given as (number, texts), in which `pattern` finds its first group: one match per line, in the
    order given."""
    out: list[LineMatch] = []
    for number, texts in lines:
        for text in texts:
            plain = " ".join(text.split())
            found = pattern.search(plain)
            if found:
                out.append(LineMatch(number, found.group(1), _snippet(plain, *found.span(1))))
                break
    return out


def hyper_v_matches(lines: Iterable[tuple[int | None, list[str]]]) -> list[LineMatch]:
    """The lines that suggest Hyper-V, with the word written the usual way."""
    usual = {"vm": "VM", "vms": "VMs"}
    return [replace(m, word=usual.get(m.word.lower(), "Hyper-V")) for m in line_matches(_HYPER_V_WORDS, lines)]
