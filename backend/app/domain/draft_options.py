"""The choices the Admin makes when generating a checklist draft, taken from SOP step params. Pure functions.

"when": {"option": "hyper_v"}   the step is copied into a draft only when that option was chosen Yes
"""

import re
from collections.abc import Callable, Iterable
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


Lines = Iterable[tuple[int | None, list[str]]]


@dataclass(frozen=True)
class Option:
    """A choice the Admin makes when generating a checklist, and the PI wording that suggests Yes.

    `label` is the question shown for it; None for Hyper-V, whose question the screen has always had. `module_types`
    are the module types it applies to (None: any). `patterns` are regular expressions, matched without regard to case
    against the text of one PI line: its name and all its bullets joined into one text, so a phrase that wrapped over
    two printed lines is found. `find` replaces that matching (Hyper-V keeps its own)."""

    key: str
    label: str | None
    module_types: tuple[str, ...] | None = None
    patterns: tuple[str, ...] = ()
    find: Callable[[Lines], list[LineMatch]] | None = None
    # True: only the setup and service lines are read, never the product line with its specification bullets. Hyper-V
    # is the one that also reads the server's product line, where an order names its VMs.
    setup_only: bool = True

    def applies_to(self, module_type: str | None) -> bool:
        return self.module_types is None or module_type in self.module_types

    def matches(self, lines: Lines) -> list[LineMatch]:
        if self.find is not None:
            return self.find(lines)
        pattern = re.compile("|".join(f"(?:{p})" for p in self.patterns), re.IGNORECASE)
        out: list[LineMatch] = []
        for number, texts in lines:
            plain = " ".join(" ".join(texts).split())
            found = pattern.search(plain)
            if found:
                out.append(LineMatch(number, " ".join(found.group(0).split()), _snippet(plain, *found.span())))
        return out


# The one table of options. A step asks for one with params.when.option; a draft gets that step only when the option
# was chosen Yes. Patterns start at a word boundary and may stop in the middle of a word ("load balanc").
OPTIONS: tuple[Option, ...] = (
    Option(HYPER_V, None, find=lambda lines: hyper_v_matches(lines), setup_only=False),
    Option(
        "security",
        "Security (content filtering, blocking sites) needed?",
        ("firewall",),
        (
            r"\bcontent\s+filter",
            r"\bunwanted\s+sites?",
            r"\bweb\s+filter",
            r"\bblock(?:ing)?\s+(?:of\s+)?(?:\w+\s+)?sites?",
        ),
    ),
    Option(
        "vpn",
        "VPN needed?",
        ("firewall",),
        (r"\bssl\s+vpn", r"\bremote\s+access\s+vpn", r"\bsite[\s-]+to[\s-]+site", r"\bwork\s+from\s+home"),
    ),
    Option(
        "multi_isp",
        "Multiple ISP and load balancing needed?",
        ("firewall",),
        (r"\bmultiple\s+isp", r"\bload\s+balanc", r"\bmulti[\s-]*wan"),
    ),
    Option(
        "email_block",
        "Public email domain blocking needed?",
        ("firewall",),
        (r"\bpublic\s+e-?mail\s+domain", r"\be-?mail\s+domain\s+block"),
    ),
    Option("bandwidth", "Bandwidth allocation needed?", ("firewall",), (r"\bbandwidth",)),
    Option(
        "policies",
        "Defining and punching policies needed?",
        ("firewall",),
        (r"\bdefining\s*(?:&|and)\s*punching", r"\bpunching"),
    ),
    Option("data_migration", "Data migration needed?", ("nas",), (r"\bmigration", r"\bporting")),
    Option(
        "backup_jobs",
        "Backup schedules needed?",
        ("nas",),
        (r"\bback\s*up\s+schedule", r"\bfiles?\s*/\s*folders?\s+back\s*up"),
    ),
    Option("remote_access", "Remote access needed?", ("nas",), (r"\bremote\s+access",)),
    Option(
        "user_access",
        "User file access needed?",
        ("nas",),
        (r"\badd\s*/\s*remove\s+users?", r"\buser\s+files?\s+access", r"\buser\s+access"),
    ),
    Option("secured_access", "Secured access needed?", ("nas",), (r"\bsecure[d]?\s+access",)),
)
OPTION_KEYS = tuple(o.key for o in OPTIONS)
LABELS = {o.key: o.label for o in OPTIONS if o.label}
