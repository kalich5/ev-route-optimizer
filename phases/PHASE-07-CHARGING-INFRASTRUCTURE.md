# Phase 07-CHARGING-INFRASTRUCTURE — Charging Infrastructure

## Purpose

Create normalized station/provider architecture and first integrations.

## Status

PLANNED

## Dependencies

06

## Required context

Always read:
- `MASTER.md`
- `STATUS.md`
- this phase file

Read only the specifications relevant to this phase.

## Scope

Implement the minimum complete functionality needed for this phase. Preserve existing functionality. Keep external integrations behind adapters and do not pull future-phase business logic into this phase.

## Acceptance criteria

Station search/status/availability work through adapters.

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

`phases/PHASE-08-PRICING-TARIFFS.md`
