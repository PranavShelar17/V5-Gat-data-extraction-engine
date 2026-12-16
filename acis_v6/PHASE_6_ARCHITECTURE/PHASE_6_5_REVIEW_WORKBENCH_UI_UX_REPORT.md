# ACIS V6 Subphase 6.5 — Review Workbench UI/UX Report

- **Route:** `/review` (`src/app/review/page.tsx`) + `ReviewMapCompare.tsx`.
- **Layout:** Production-restriction banner at top, live 8-card review summary strip, left paginated queue sidebar (Village, Priority, Decision, v2-only, Gat search), and 4-tab inspection workspace (`MapLibre Comparison`, `Difference Analysis`, `GCP & Survey Reference`, `Audit & Review History`).
- **Limitation:** Headless browser screenshot capture was not run during this build; `tsc --noEmit` and `next build` (`14/14` routes) verified compilation.
