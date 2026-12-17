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
