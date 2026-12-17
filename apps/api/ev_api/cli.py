"""Admin CLI. Bootstrap the first admin inside the container:

    docker compose -f docker/compose.yml exec ev-api python -m ev_api.cli create-admin \
        --email you@example.com --name "Your Name"
"""

import argparse
import getpass
import sys

from ev_api.db import SessionLocal
from ev_api.modules.users import service
from ev_api.modules.users.models import Role

MIN_PASSWORD_LENGTH = 12


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ev_api.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="create an ADMIN account")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    args = parser.parse_args(argv)

    password = getpass.getpass("Password: ")
    if len(password) < MIN_PASSWORD_LENGTH:
        print(f"Password must have at least {MIN_PASSWORD_LENGTH} characters.", file=sys.stderr)
        return 1
    if getpass.getpass("Repeat password: ") != password:
        print("Passwords do not match.", file=sys.stderr)
        return 1

    with SessionLocal() as db:
        try:
            user = service.create_user(db, args.email, args.name, password, Role.ADMIN)
        except service.EmailTaken:
            print("Email already registered.", file=sys.stderr)
            return 1
    print(f"Admin created: {user.email}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
