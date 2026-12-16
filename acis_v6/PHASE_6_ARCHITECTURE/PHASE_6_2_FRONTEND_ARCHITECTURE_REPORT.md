# ACIS V6 Subphase 6.2 — Frontend Architecture Report

**Location:** `acis_v6/frontend/`  
**Framework:** Next.js `15.5.31` (App Router), React `19.0.0`, TypeScript `5.7.2`, Tailwind CSS `4.0.0`, `lucide-react`.

---

## 1. Directory & Component Structure

- **`src/lib/api.ts`:** Typed fetch wrapper targeting `NEXT_PUBLIC_API_BASE_URL` (default `http://127.0.0.1:8000`) with `ApiError` handling and `cache: "no-store"` so live PostgreSQL queries are never stale-cached.
- **`src/lib/auth.tsx`:** React `AuthProvider` managing session bearer tokens in `sessionStorage`, verifying active session via `GET /api/v1/auth/me`, and revoking tokens on `logout()` via `POST /api/v1/auth/logout`.
- **`src/components/AppShell.tsx`:** Collapsible left navigation rail (`240px` expanded / `64px` collapsed on desktop, slide-over drawer on mobile), role-filtered links, top Epistemic Status pill (`UNVERIFIED_NO_GCP`), user/role badge, and Logout button.
- **Scope Guard:** No MapLibre GL JS dependency or `/map` tile rendering was added in Subphase 6.2; `/map`, `/exports`, and `/admin/users` render clean `PlannedPlaceholder` views awaiting Subphase 6.3+.
