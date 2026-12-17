# Coding Standards

- Prefer clarity over cleverness.
- Keep modules focused.
- Use typed interfaces.
- Keep business logic out of controllers.
- Keep external integrations behind adapters.

Python:
- type hints
- Pydantic
- SQLAlchemy
- Alembic
- formatter/linter
- tests

TypeScript:
- strict mode
- avoid unnecessary any
- typed API boundaries
- reusable components

Database:
- migrations only
- explicit indexes
- spatial indexes where useful
- no destructive migrations without explicit intent

Security:
- no secrets in source
- no real credentials in tests
