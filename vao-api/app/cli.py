"""Create the first ICX admin. There is no open sign-up, so this is the only way in.

    uv run python -m app.cli create-user --email you@example.com --name "Your Name" --role icx_admin

The password is asked for on the terminal (or read from VAO_NEW_PASSWORD), never on the command line.
"""

import argparse
import asyncio
import getpass
import os
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import IntegrityError

from app.db import get_sessionmaker
from app.models import User
from app.permissions import Role
from app.security import hash_password, password_problem


async def _create(email: str, name: str, role: Role, language: str, password: str) -> None:
    async with get_sessionmaker()() as session:
        session.add(
            User(
                email=email.lower(),
                full_name=name,
                password_hash=hash_password(password),
                role=role.value,
                language=language,
            )
        )
        try:
            await session.commit()
        except IntegrityError:
            sys.exit(f"A user with the email {email} already exists")
    print(f"Created {role.value} {email}")


async def _seed_demo() -> None:
    from sqlalchemy import func, select

    from app.demo_data import build_demo
    from app.models import Finding

    async with get_sessionmaker()() as session:
        if (await session.execute(select(func.count()).select_from(Finding))).scalar_one():
            sys.exit("The findings table is not empty; demo data is only for an empty database")
        findings, proposals = build_demo()
        session.add_all(findings)
        await session.flush()
        for pr in proposals:
            session.add(pr)
        await session.commit()
    print(f"Created {len(findings)} demo findings and {len(proposals)} demo proposals (source=demo)")


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("seed-demo-findings", help="demo findings for screens, never for a real client")
    d.add_argument("--yes-demo", action="store_true", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--role", required=True, choices=[r.value for r in Role])
    c.add_argument("--language", default="ar", choices=["ar", "en"])
    args = p.parse_args()

    if args.cmd == "seed-demo-findings":
        asyncio.run(_seed_demo())
        return

    # Same check the login form uses, so nobody is created who could never sign in.
    try:
        args.email = validate_email(args.email, check_deliverability=False).normalized
    except EmailNotValidError as e:
        sys.exit(f"Invalid email: {e}")

    password = os.environ.get("VAO_NEW_PASSWORD") or getpass.getpass("Password: ")
    problem = password_problem(password)
    if problem:
        sys.exit(problem)
    asyncio.run(_create(args.email, args.name, Role(args.role), args.language, password))


if __name__ == "__main__":
    main()
