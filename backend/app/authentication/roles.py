"""Role constants shared across the backend."""

ROLE_USER = "user"
ROLE_SUPER_ADMIN = "super_admin"

# Roles from older versions that are automatically upgraded to super_admin.
LEGACY_ADMIN_ROLES = {"developer"}

VALID_ROLES = {ROLE_USER, ROLE_SUPER_ADMIN}


def normalize_role(role: str | None) -> str:
    value = str(role or ROLE_USER).strip().lower()
    if value in LEGACY_ADMIN_ROLES:
        return ROLE_SUPER_ADMIN
    return value if value in VALID_ROLES else ROLE_USER


def is_super_admin(user: dict | None) -> bool:
    return normalize_role((user or {}).get("role")) == ROLE_SUPER_ADMIN
