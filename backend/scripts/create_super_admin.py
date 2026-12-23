"""Create (or promote) the Super Admin account.

Run from the backend folder:
    .\\venv\\Scripts\\python.exe -m scripts.create_super_admin

This is the ONLY way to get super admin access. Registering through the
website always creates a normal user.
"""

import getpass
import re
import sys
from datetime import datetime, timezone

from app.database.connection import get_database

from app.authentication.password_policy import password_problems
from app.authentication.roles import ROLE_SUPER_ADMIN
from app.config.settings import settings
from app.models.documents import create_user_document
from app.routers.auth_routes import hash_password

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def ask(prompt: str) -> str:
    value = input(prompt).strip()
    if not value:
        sys.exit("Cancelled: value is required.")
    return value


def main() -> None:
    db = get_database()

    email = ask("Super admin email: ").lower()
    if not EMAIL_RE.match(email):
        sys.exit("Invalid email address.")

    existing = db.users.find_one({"email": email})
    now = datetime.now(timezone.utc)

    if existing:
        answer = input(f"{email} already exists (role: {existing.get('role')}). Promote to super admin? [y/N]: ")
        if answer.strip().lower() != "y":
            sys.exit("Cancelled.")
        update = {"role": ROLE_SUPER_ADMIN, "status": "active", "email_verified": True}
        if input("Also reset the password? [y/N]: ").strip().lower() == "y":
            update["password_hash"] = hash_password(_ask_password())
        db.users.update_one({"_id": existing["_id"]}, {"$set": update})
        print(f"\n{email} is now a super admin.")
        return

    name = ask("Full name: ")
    password = _ask_password()
    doc = create_user_document(
        name=name,
        email=email,
        password_hash=hash_password(password),
        role=ROLE_SUPER_ADMIN,
        email_verified=True,
    )
    doc["email_verified_at"] = now
    db.users.insert_one(doc)
    print(f"\nSuper admin created: {email}\nSign in on the website, then open /admin.")


def _ask_password() -> str:
    password = getpass.getpass("Password (8+ chars, 1 capital, 1 number, 1 symbol; hidden): ")
    problems = password_problems(password)
    if problems:
        sys.exit("Password must have " + ", ".join(problems) + ".")
    if getpass.getpass("Repeat password: ") != password:
        sys.exit("Passwords do not match.")
    return password


if __name__ == "__main__":
    main()
