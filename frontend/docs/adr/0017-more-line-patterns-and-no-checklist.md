# 0017. More line patterns, and "No checklist needed"

Date: 2026-12-10
Status: Accepted. Extends 0015 and 0016.

## Context

Many order lines came out Unknown, or as a Server when they were a rack. A module of "Not set" meant both "not decided yet" and "needs no checklist".

## Decision

- A server operating system licence or CAL is a subscription of the server, paired like other Windows Server lines. It needs "Windows Server", or "Microsoft Windows" with a release year (2012 to 2025) or edition wording, and licence wording (licence, OEM, CAL, core, edition, Standard, Datacenter, Essentials). Client Windows, laptops, notebooks, desktops (not "Remote Desktop") and named server hardware never match.
- A line of a per-project module with no other clue is a subscription, or a service when it says "charges". "Backup software" now means the Backup software module.
- UPS, batteries, rack cabinets (rack with 12U, 22U, 42U, cabinet or enclosure), rack dressing, rack mount kits and PDUs need no checklist. They are products, or services when they say installation, dressing or charges, and are never paired by the rules. A line that names a server outright is not one of these.
- A line's module can be "No checklist needed" (stored as `none`): it makes no module and no checklist. The rules also set it for a service that has no module and no pairing. A person's choice is never overwritten.
- "Not set" means not decided yet. The classification cannot be confirmed while a line is "Not set" and not paired.

## Consequences

- No server change: lines are stored as they are, and the module value is not validated there.
- Lines classified before this stay "Not set" until the rules are run again or a person decides, so an unconfirmed project may ask for decisions it did not ask for before. Confirmed projects are unchanged.
