# Phase 12-ACTIVE-TRIP — Active Trip

## Purpose

Build live trip monitoring, recalculation and Night Driving Mode.

## Status

PLANNED

## Dependencies

11

## Required context

Always read:
- `MASTER.md`
- `STATUS.md`
- this phase file

Read only the specifications relevant to this phase.

## Scope

Implement the minimum complete functionality needed for this phase. Preserve existing functionality. Keep external integrations behind adapters and do not pull future-phase business logic into this phase.

## Acceptance criteria

Active trip is usable on iPhone and handles stale/live data safely.

## Validation

Run relevant:
- unit tests
- integration tests
- lint
- type checks
- migration checks
- build

## Documentation

Update `STATUS.md` and relevant documentation when the implementation changes project state.

## Out of scope

Do not implement future phases unless explicitly required.

## Next phase

`phases/PHASE-13-ANDROID-ARTEMIS.md`
