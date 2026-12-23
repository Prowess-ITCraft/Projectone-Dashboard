"""Which firewall brand a module is, from the words of its order lines. Pure functions.

The words are the brand words of the frontend's firewall pairing (domain/classification.js brandsIn, with the brand
list and module rules in domain/modules.js): FortiGate, FortiWiFi and FortiGuard all count as the brand Fortinet. A
firewall module keeps the module type "firewall" on the project; the SOP set it gets is named after its brand.
"""

import re
from collections.abc import Iterable

FORTIGATE, SOPHOS = "fortigate", "sophos"

# whole words or word starts, any case; "XG 135", "XGS-88" and "XGS100" count, "xgsomething" does not
_BRANDS = {
    FORTIGATE: re.compile(r"fortigate|fortinet|fortiwifi|fortiguard", re.IGNORECASE),
    SOPHOS: re.compile(r"sophos|\bxgs?(?![a-z])", re.IGNORECASE),
}

FIREWALL = "firewall"


def brand_in(text: str) -> str | None:
    """The one brand a line names, or None when it names none or both (it cannot decide)."""
    found = [brand for brand, words in _BRANDS.items() if words.search(text)]
    return found[0] if len(found) == 1 else None


def brand_of(titles: Iterable[str]) -> str | None:
    """The brand of a module: the first line, in the order given (the main product line first, then the lines paired
    to it), that names exactly one brand. None when no line does."""
    for title in titles:
        brand = brand_in(title)
        if brand:
            return brand
    return None


def set_type(brand: str | None) -> str | None:
    """The module type of the SOP set for a firewall of this brand; None when the brand is not known."""
    return f"{FIREWALL}-{brand}" if brand else None
