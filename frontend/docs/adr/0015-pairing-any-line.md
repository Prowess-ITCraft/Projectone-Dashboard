# 0015. Pairing any line, and Windows Server lines to their server

Date: 2026-12-07
Status: Accepted. Extends the pairing part of 0008.

## Context

A Windows Server licence line is a subscription of the server module, so it made a Server module of its own: one physical server gave two Server modules and two Server checklists. Only service lines could be paired, so the Admin had to change the licence's kind by hand to pair it.

## Decision

- A line is a Windows Server line when its description says "Windows Server" together with licence wording (licence or license, OEM, CAL, core) or setup wording (setup, installation, configuration, Active Directory, domain setup, user creation, group policy). `domain/classification.js` pairs it to the nearest server line above it, else the nearest one below; with no server line it is left as the other rules made it. A server line is a product of the server module that is not itself a Windows Server line. The kind is not changed.
- The pairing is marked `pairCheck` ("Please check") when the rule was unsure: the server is below the line, or the line sits between two servers with other lines between it and the server above, or it is 3 or more lines from its server (other Windows Server lines do not count).
- Every line can be paired, by the rules or by a person, to a product or subscription line. A paired product or subscription makes no module of its own: it joins the module of the line it is paired to (`pairedLineIds`), following pairings through. A line cannot be paired with itself or in a circle.
- Each line records where its pairing came from (`pairingSource`: rule or manual), shown as "By rule" or "Set by a person". A pairing a person set, or removed, is never changed by the rules. "Run the rules again" keeps every line a person changed exactly as it is, and the rules read those lines as they are.
- Once the classification is confirmed (modules exist), no line changes and the rules do not run, as before. Reopening the classification removes the modules; confirming again builds new ones. Existing checklists are never changed by this: they show on the Checklists tab as "no longer in the order".

## Consequences

- Lines stored before this change have no `pairingSource`; their source is read from the line's own source.
- The rule's words are in code, not in the stored rules an Admin may edit later.
