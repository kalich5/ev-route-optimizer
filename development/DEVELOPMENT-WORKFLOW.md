# Development Workflow

For each task:

1. Read `MASTER.md`.
2. Read `STATUS.md`.
3. Identify current phase.
4. Read only that phase file.
5. Read only required specifications.
6. Read relevant ADRs if the task touches those decisions.
7. Inspect current source/tests/migrations/Docker.
8. Make a short implementation plan.
9. Implement incrementally.
10. Run tests, lint, type checks, migrations and builds.
11. Update `STATUS.md` and relevant docs.

Do not load future phases by default.
Do not perform unrelated refactors.
Research current official documentation before external integrations.
