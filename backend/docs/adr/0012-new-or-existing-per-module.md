# 0012. New or existing is decided per module

Date: 2026-12-16
Status: Accepted. Changes the flow of frontend ADR 0008 (the entry path).

## Context

One proforma invoice can mix components: a server reconfiguration, a new endpoint protection setup, a new backup and a
new firewall. An entry path chosen for the whole project (post-audit, new infrastructure, restructuring) was therefore
misleading. The product owner decided the choice is made per component, suggested from that component's own order lines
and confirmed by the Admin.

## Decision

- **A new project is not asked for an entry path.** A stored `entryPath` is kept as it is and decides nothing. The stage
  tracker and the intake confirmation no longer need one.
- **The suggestion** reads the module's own proforma invoice lines only (its product line and the lines joined to it,
  with their specification bullets; lines that need no checklist are not read). A whole word of one list
  (`EXISTING_SETUP_WORDS` in `app/domain/work_type.py`: reconfiguration, re-configuration, reconfigure, re-configure,
  restructuring, re-installation, reinstall, migration, existing; "upgrade" is left out on purpose) suggests "Existing
  setup" and the first such line is named. Otherwise the suggestion is "New installation". The Admin can change it; the
  server never applies it by itself.
- **No existing-setup SOP set, no checklist.** For work type `existing`, a module with no published set of its type and
  that work type (nor a general one for that work type) gets "Reconfiguration steps for this module are not available
  yet" (`reconfiguration_not_available`). New installation steps are never used in their place. This is decided by
  looking up SOP sets, not by module names.
- **Work type of a project**, from `GET /work-types`: per module the type of its checklist, else the suggestion; New
  installation, Reconfiguration, Mixed, or "-" when there is no module and no checklist.
- **A server service with no server product** still makes one Server module (the data layer's module building), so the
  reconfiguration of a server the customer already owns has somewhere to hang its checklist.
- **Post-audit** is not new-or-existing: it means the work follows a PrismSuite audit report. Attaching the report marks
  the project (the PrismSuite badge), as before. The old `post_audit` value of earlier projects is still shown.

## Consequences

- A firewall or NAS that is being reconfigured gets no checklist until such a SOP set is written.
- A new firewall gets the set of its brand, `firewall-fortigate` or `firewall-sophos`, read from the words of its main
  product line first and then the lines paired to it (`domain/firewall_brand.py`, the brand words of the pairing in the
  frontend). A firewall whose brand is not one of these, or cannot be told, gets no checklist and never the general
  set: the screen says "Checklist steps for this brand are not available yet" and the server answers 404
  `checklist_brand_not_available`. A NAS uses the set of module type `nas`. Two firewalls in one PI are two modules,
  each with its own set.
- The words are a plain match: "integration with the existing network" also suggests an existing setup. The Admin decides.
- Any server service line without a server product now makes a Server module, not only a reconfiguration one.
- Purchase orders are not read for the suggestion, as for the Hyper-V one (ADR 0009).
