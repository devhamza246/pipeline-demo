# Dashboard redesign: "transit line"

## Why
The dashboard works but is a plain dark table page: no logo or favicon, no explanation of what it is,
no hint that the run chain is clickable, no live progress. It is a portfolio demo, so a first-time
visitor must understand it in ten seconds and enjoy poking at it.

## Direction
Transit map. The seven pipeline steps are stations on one line; each zone has its own line colour
(Collect amber, Shape teal, Enrich violet, Deliver blue). Night-service dark by default, light via
system preference or a toggle. Bricolage Grotesque (signage-like display + body) and JetBrains Mono (logs, counts).
Other demos use proofing desk, dispatch desk and measuring-instrument sheet, all warm paper; this one is cool, dark and line-based.
On phones the line turns vertical (a classic metro strip) and each station's log opens under it.

## Scope
- Brand: SVG logo/mark, favicon.svg/.ico, apple-touch-icon, 1200x630 og image, meta tags.
- Navigation: sticky header (How it works, Run, Documents, About), Guide dialog, links to GitHub README and the portfolio.
- Onboarding: hero with 3 steps, legend, per-station explanation, empty states, honest-limits section.
- Interaction (htmx, vendored, no inline JS): live run polling, station detail on click/keyboard, run history picker,
  debounced search + category chips, per-row scraped-text reveal, exports (also for the filtered view).
- Quality: 375px to desktop, WCAG AA contrast, focus rings, reduced motion, CSP without inline script/style.

## Non-goals
No schema change, no new Python dependency, no change to pipeline/fetcher/enrich behaviour,
Run now keeps its public cooldown, no new sources.

## Approaches considered
1. Full SPA (React/Vite): rejected, CLAUDE.md says FastAPI + Jinja, no Node.
2. Server-rendered Jinja + htmx fragments + a little vanilla JS (chosen): keeps no-JS fallback, tiny.
3. Skin the existing page only: rejected, does not give polling, selection or onboarding.
