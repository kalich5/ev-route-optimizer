# ADR-006 — Modular monolith backend

Decision: the backend is one Python package (`apps/api/ev_api`) with business modules and adapters, run as two processes (`ev-api`, `ev-worker`) from one image. The top-level `services/` and `collectors/` directories suggested in MASTER §11 are not created; they map to `ev_api/modules/` and `ev_api/adapters/`.

Reason: one family-scale deployment on a single VM; fewer images, no network calls between internal parts, one migration history, simpler tests. Boundaries are kept by dependency rules, not by containers.

Consequences:
- Rules in `specs/SYSTEM-ARCHITECTURE.md` (modules never import adapters, optimizer is pure, modules own their tables) must hold in review.
- A part may move into its own container later (e.g. an unstable provider collector) without changing its port.
