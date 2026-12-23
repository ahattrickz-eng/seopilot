"""Strong password rules shared by registration, admin user creation and scripts."""

import re

from fastapi import HTTPException, status

MIN_LENGTH = 8
MAX_LENGTH = 72  # bcrypt limit

RULES = [
    (lambda p: len(p) >= MIN_LENGTH, f"at least {MIN_LENGTH} characters"),
    (lambda p: re.search(r"[A-Z]", p) is not None, "1 capital letter"),
    (lambda p: re.search(r"\d", p) is not None, "1 number"),
    (lambda p: re.search(r"[^A-Za-z0-9]", p) is not None, "1 symbol"),
]


def password_problems(password: str) -> list[str]:
    password = password or ""
    problems = [msg for check, msg in RULES if not check(password)]
    if len(password.encode("utf-8")) > MAX_LENGTH:
        problems.append(f"at most {MAX_LENGTH} characters")
    return problems


def enforce_password_policy(password: str) -> None:
    problems = password_problems(password)
    if problems:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must have " + ", ".join(problems) + ".",
        )
