# Frontend Design

Stack:
- Next.js
- React
- TypeScript strict
- Material UI

Style:
modern, clean, minimalist, professional, technological.

Avoid:
- legacy enterprise UI
- generic Bootstrap appearance
- excessive gradients
- excessive shadows
- oversized toy controls
- clutter
- tiny touch targets

## Responsive layouts

The application must be designed as a true multi-form-factor interface, not as a desktop layout that is merely shrunk.

### iPhone

Mobile-first interaction:
- top bar
- cards
- bottom navigation
- bottom sheets
- touch-first controls
- one-handed use where practical
- compact active-trip view

### iPad

iPad is a first-class supported platform because the application will be used regularly on iPads.

Support both:
- portrait
- landscape

The iPad layout must make use of the larger screen rather than simply stretching the iPhone UI.

Preferred patterns:
- split view with map + route/planning panel
- persistent navigation where appropriate
- larger route and charging cards
- more information visible simultaneously
- optimized touch targets
- side panels/bottom sheets depending on available width
- efficient use of iPad Pro screen sizes
- support for changing window widths and multitasking/split-screen scenarios
- no critical controls positioned only for mouse/hover interaction

The application should remain fully usable with touch and should not depend on a physical keyboard, mouse or trackpad.

### Desktop

Desktop layout:
- persistent sidebar/navigation
- large map
- route/planning panel
- statistics/details
- efficient use of wide screens

### Responsive behavior

Define explicit responsive breakpoints and layout rules for:
- small phones
- large phones
- iPad portrait
- iPad landscape
- iPad Pro / large tablets
- desktop
- wide desktop

Do not treat "tablet" as one generic breakpoint.

The same information architecture and component system should be shared across devices, while the composition and density can change significantly between phone, iPad and desktop.

Reusable components should cover:
buttons, cards, status chips, price, SoC, charging power, route summary, route alternatives, station cards, vehicle cards, tariff cards, alerts, navigation, map, route timeline, charging stops, reliability badges.

## Breakpoints (implemented, `apps/web/components/theme.ts`)

Composition follows width; touch density follows `@media (pointer: coarse)`, because an iPad Pro in landscape (1366–1376 px) is wider than many laptops.

| Device class | Width | MUI key | Navigation | Home composition |
|---|---|---|---|---|
| Small phone | < 390 | `xs` | top bar + bottom navigation | stacked cards |
| Large phone | 390–599 | `xs` | top bar + bottom navigation | stacked cards |
| Phone landscape / small tablet | 600–743 | `sm` | top bar + bottom navigation | stacked cards |
| iPad portrait | 744–1023 | `md` | navigation rail (88 px) | stacked, wider padding |
| iPad landscape / iPad Pro | 1024–1279 | `lg` | permanent drawer (240 px) | map 8/12 + planning panel 4/12 |
| Desktop | 1280–1599 | `xl` | permanent drawer | map 8/12 + panel 4/12 |
| Wide desktop | ≥ 1600 | `wide` | permanent drawer | map 9/12 + panel 3/12 |

- Touch (`pointer: coarse`): buttons, icon buttons and list items are at least 44 px tall.
- Safe areas: the top bar, drawer and bottom navigation pad with `env(safe-area-inset-*)` (`viewport-fit=cover`).
- Theme: Light / Dark / Auto (system), stored on the device by MUI (`localStorage`); an inline script applies it before first paint. The dark palette uses a near-black background for OLED.
- UI text is Czech; no i18n framework yet.

## Map (decided)

MapLibre GL JS with OpenStreetMap raster tiles (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`), following the OSMF tile usage policy: visible "© OpenStreetMap contributors" attribution, browser default Referer, only the tiles in view, no prefetching, no offline caching (the service worker ignores cross-origin requests). Tile requests tell the OSMF which map area is viewed. Moving to self-hosted or another provider's tiles is a change of the tile URL in `components/PlanMap.tsx`. OSM raster tiles are light only, also in dark mode.

Station names shown on the map are crowd-sourced (Open Charge Map) and are only ever set as text, never as HTML.

## Active trip and Night Driving Mode (Phase 12)

- `/routes/trip`: recommendation first, then ETA, remaining km, SoC now (with data age), expected SoC at the next charger or destination, next charger; buttons Přepočítat / Ukončit cestu / Zrušit (>= 44 px on touch). Polls every 30 s and refetches when the app becomes visible (iOS pauses timers in the background); asks for a screen wake lock where supported.
- Stale or missing live data: a warning banner, plan values labelled as such, replan disabled.
- Night Driving Mode: Auto (20:00-06:00 local), Noc, Den, stored per device. It styles only the trip view (black background, dimmed text, no transitions, no map) and never changes the app's Light / Dark / Auto setting.
