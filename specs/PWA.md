# PWA

URL:
`https://ev.example.com` (placeholder)

Requirements:
- manifest
- service worker
- offline fallback
- safe cache
- Apple touch icon
- standalone mode
- iOS metadata
- deep links
- fast startup

Do not cache credentials unnecessarily.

Support future native clients by keeping the backend client-independent.

## Implementation (Phase 03)

- Manifest `app/manifest.ts` (standalone, `start_url` and `scope` `/`); icons are generated as PNGs at build time by `app/icon.tsx` (`/icon/192`, `/icon/512`, `/icon/maskable`) and `app/apple-icon.tsx` (180 px).
- iOS: `appleWebApp` metadata, `viewport-fit=cover`, light/dark `theme-color`.
- Service worker `public/sw.js` (hand-written, registered only in production builds, served with `Cache-Control: no-cache`):
  - `/api/*` is never touched or cached;
  - navigations go to the network; on failure the browser is redirected to `/offline`, the only cached HTML;
  - `/_next/static/*` (content-hashed) is cache-first;
  - install precaches `/offline` and the static assets it references; bump `VERSION` when the offline page changes.
- Deep links: every page has its own URL; the auth guard sends unauthenticated users to `/login`.
- Not yet: push notifications, background sync, install prompt UI.
