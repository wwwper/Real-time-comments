import argparse
import asyncio
import getpass
import os

from sqlalchemy.dialects.postgresql import insert

from app.db import database, engine
from app.db.schema import users
from app.run import select_event_loop
from app.services.session import hasher


async def create_user(args):
    password = os.environ[args.password_env] if args.password_env else getpass.getpass("Password: ")
    if not 12 <= len(password) <= 256:
        raise SystemExit("Use a password between 12 and 256 characters.")
    if not 1 <= len(args.username) <= 64 or not 1 <= len(args.name) <= 64:
        raise SystemExit("Username and display name must have 1 to 64 characters.")
    try:
        async with database.begin() as db:
            result = await db.execute(
                insert(users)
                .values(
                    username=args.username,
                    display_name=args.name,
                    password_hash=hasher.hash(password),
                    avatar_url=f"/static/avatars/{args.avatar}.png" if args.avatar else None,
                )
                .on_conflict_do_nothing()
                .returning(users.c.id)
            )
            if result.scalar_one_or_none() is None:
                raise SystemExit("Username already exists.")
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    user = commands.add_parser("create-user")
    user.add_argument("username")
    user.add_argument("name")
    user.add_argument("--password-env")
    user.add_argument("--avatar", choices=["lin", "chen"])
    args = parser.parse_args()
    select_event_loop()
    asyncio.run(create_user(args))


if __name__ == "__main__":
    main()
