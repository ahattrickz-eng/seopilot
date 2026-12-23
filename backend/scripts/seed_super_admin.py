"""Seed (create or update) a super admin without prompts.

Run from the backend folder:
    .\\venv\\Scripts\\python.exe -m scripts.seed_super_admin --email admin@gmail.com --password "Admin@123"

Safe to run many times: an existing user with that email is promoted to
super_admin and gets the given password; otherwise a new one is created.
"""

import argparse
import sys
from datetime import datetime, timezone

from app.database.connection import get_database

from app.authentication.password_policy import password_problems
from app.authentication.roles import ROLE_SUPER_ADMIN
from app.config.settings import settings
from app.models.documents import create_user_document
from app.routers.auth_routes import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed a super admin account")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="Super Admin")
    args = parser.parse_args()

    email = args.email.strip().lower()
    problems = password_problems(args.password)
    if problems:
        sys.exit("Password must have " + ", ".join(problems) + ".")

    db = get_database()
    now = datetime.now(timezone.utc)
    existing = db.users.find_one({"email": email})

    if existing:
        db.users.update_one(
            {"_id": existing["_id"]},
            {"$set": {
                "role": ROLE_SUPER_ADMIN,
                "status": "active",
                "email_verified": True,
                "password_hash": hash_password(args.password),
            }},
        )
        print(f"Updated existing user {email}: now super_admin, password reset.")
        return

    doc = create_user_document(
        name=args.name,
        email=email,
        password_hash=hash_password(args.password),
        role=ROLE_SUPER_ADMIN,
        email_verified=True,
    )
    doc["email_verified_at"] = now
    db.users.insert_one(doc)
    print(f"Created super admin {email}.")


if __name__ == "__main__":
    main()
