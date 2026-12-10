# 0016. Server wording, subscription wording and one module per project

Date: 2026-12-10
Status: Accepted. Extends 0015.

## Context

Order lines for some server brands came out as Unknown, a Windows setup line that did not say "Windows Server" was left unpaired, and two endpoint protection lines made two modules.

## Decision

- A line of the Server module that names a known server brand or model, or a tower, rack or blade server, is a product (`server-hardware` kind rule). The rule applies only to the Server module.
- "Year", "Years", "subscription" and "renewal" mean subscription, after the service and hardware rules. "Year" does not count on a line that mentions a warranty.
- A line with "Windows" and two different setup words is paired to a server like a Windows Server line (ADR 0015). Client Windows (7 to 11, laptops, notebooks), hardware products and lines of another module are left alone.
- Per project: Endpoint protection, Backup software, Cloud backup, Hosted disaster recovery, Privileged access. Further product or subscription lines of these are paired to the first (`same-module-pairing`).
- Per machine: Server, Domain controller, Firewall, NAS, Router, Managed switch, Access switch. Each line keeps its own module.

Exception: an Endpoint protection, Backup software or Cloud backup product or subscription that says "for server(s)", "server edition", "server licence" or "server protection" belongs to the server. When the document has a server line it is paired to it (`for-server-pairing`, with the same choice of server and "Please check" as Windows setup lines) and does not join the project's module of its type. A line that also says "for Client", "for Endpoint", "for Workstation" or "for Desktop" is left alone, and so is every such line when there is no server line.

## Consequences

- Pairing works within one document, as before.
- Rules an Admin has stored replace the defaults and do not get these new words.
- Lines already classified change only when "Run the rules again" is used; lines a person changed never do.
