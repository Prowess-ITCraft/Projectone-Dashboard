# 0019. Theme tokens and top navigation

Date: 2026-12-16
Status: Accepted

## Context

The approved "Version 3" design is flat, with a blue accent, Inter and a navigation bar across the top. The office server may have no internet, so nothing can be loaded from another site. This changes the look of ADR 0005 and the desktop layout of ADR 0006.

## Decision

- **One file for the look.** `src/styles/tokens.css` holds every colour (a light and a dark set), radius, shadow and font. Other stylesheets use the names only. The names from ADR 0005 are kept and now point at the theme colours, so existing screens follow without layout changes.
- **Inter** comes from the `@fontsource-variable/inter` package and is bundled with the app.
- **Top navigation above 860px** (`src/app/TopNav.jsx`): logo, tabs, search (Ctrl+K), theme, alerts, account menu. The tabs come from the same `navGroups` as before, so permissions are unchanged. Questionnaire opens its two links beneath its tab. Below 1180px the tabs take a second line.
- **Phones are unchanged:** top strip, drawer and bottom bar.
- **The logo** is named in `src/lib/logo.js`; `index.html` uses the same file for the tab icon.
- **The dashboard** is worked out in `src/domain/dashboard.js` from records the app already reads (projects, customers, assignments, accounts). It adds no API endpoint.

## Consequences

- The sidebar can no longer be collapsed on wide screens, because there is none.
- "Reset all data" (development tools only) is in the account menu on wide screens.
- "Format required" is not shown under Needs attention: it lives in each project's checklists, and reading them would take one request per project.
- The old overview (network topology, task status, progress by pillar, recent activity) is gone.
- The rainbow line, step colours and glows on the sign-in page are tokens too.
