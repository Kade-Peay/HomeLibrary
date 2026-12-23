"""Create an admin account, or reset an existing admin's password.

Locally:     python -m app.create_user
On the Pi:   docker compose exec library-backend python -m app.create_user

Prompts for the password so it never ends up in shell history or a file.
"""
import argparse
import getpass
import sys

from sqlmodel import Session, delete, select

from .db import create_db, engine
from .models import AuthSession, User
from .security import hash_password

MIN_PASSWORD_LENGTH = 10


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", help="login email (prompted if omitted)")
    parser.add_argument("--name", help="display name, e.g. Kade (prompted for new accounts if omitted)")
    args = parser.parse_args()

    email = (args.email or input("Email: ")).strip().lower()
    if "@" not in email:
        sys.exit("That doesn't look like an email address.")

    create_db()
    with Session(engine) as session:
        user = session.exec(select(User).where(User.email == email)).first()
        if user:
            print(f"{user.name} <{email}> already exists. Setting a new password (this logs them out everywhere).")
        else:
            name = (args.name or input("Display name: ")).strip()
            if not name:
                sys.exit("A display name is required.")

        password = getpass.getpass("Password: ")
        if len(password) < MIN_PASSWORD_LENGTH:
            sys.exit(f"Use at least {MIN_PASSWORD_LENGTH} characters. The site is public, so this matters.")
        if getpass.getpass("Password again: ") != password:
            sys.exit("Passwords didn't match.")

        if user:
            user.password_hash = hash_password(password)
            session.exec(delete(AuthSession).where(AuthSession.user_id == user.id))
        else:
            user = User(name=name, email=email, password_hash=hash_password(password))
        session.add(user)
        session.commit()
        print(f"Saved admin account for {user.name} <{email}>.")


if __name__ == "__main__":
    main()
