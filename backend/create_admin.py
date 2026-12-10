"""Create or reset a privileged account. Use it on a database you upgraded with
`alembic upgrade head`, where existing people have no password yet.

    python create_admin.py you@minet.example "Your Name"                 Super admin
    python create_admin.py it@minet.example "IT Support" --role ITAdmin  another role

Prints a temporary password. You must change it at first sign-in.
"""
import sys

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.security import ADMIN_ROLE, ROLES, generate_temp_password, hash_password


def initials(name: str) -> str:
    return "".join(w[0] for w in name.split()[:2]).upper() or "A"


def main(email: str, name: str, role: str = ADMIN_ROLE) -> None:
    email = email.strip().lower()
    temp = generate_temp_password()
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(name=name, initials=initials(name), email=email)
            db.add(user)
        user.role, user.is_active = role, True
        user.password_hash, user.must_change_password = hash_password(temp), True
        user.failed_attempts, user.locked_until = 0, None
        db.commit()
    print(f"Innovation admin ready: {email}\nTemporary password: {temp}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    role = ADMIN_ROLE
    if "--role" in sys.argv:
        role = sys.argv[sys.argv.index("--role") + 1]
        args = [a for a in args if a != role]
    if not args or role not in ROLES:
        sys.exit(__doc__ + "\nRoles: " + ", ".join(ROLES))
    main(args[0], args[1] if len(args) > 1 else "Super Admin", role)
