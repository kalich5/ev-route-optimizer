# Phase 01-ARCHITECTURE — Architecture

## Purpose

Define service boundaries, data flows, failure isolation and integration interfaces.

## Status

PLANNED

## Dependencies

00

## Required context

Always read:
- `MASTER.md`
- `STATUS.md`
- this phase file

Read only the specifications relevant to this phase.

## Scope

Implement the minimum complete functionality needed for this phase. Preserve existing functionality. Keep external integrations behind adapters and do not pull future-phase business logic into this phase.

## Acceptance criteria

Architecture documented and boundaries stable.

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

`phases/PHASE-02-BACKEND.md`
