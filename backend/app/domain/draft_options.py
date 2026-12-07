"""The choices the Admin makes when generating a checklist draft, taken from SOP step params. Pure functions.

"when": {"option": "hyper_v"}   the step is copied into a draft only when that option was chosen Yes
"""

import re
from collections.abc import Iterable
from typing import Any

HYPER_V = "hyper_v"

# whole words only, so VMware and DVM do not match
_HYPER_V_WORDS = re.compile(r"\b(vms?|hyper[\s-]?v)\b", re.IGNORECASE)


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


def hyper_v_word(texts: Iterable[str]) -> str | None:
    """The first word in these texts that suggests Hyper-V, written the usual way, or None."""
    for text in texts:
        found = _HYPER_V_WORDS.search(text)
        if found:
            word = found.group(1).lower()
            return {"vm": "VM", "vms": "VMs"}.get(word, "Hyper-V")
    return None
