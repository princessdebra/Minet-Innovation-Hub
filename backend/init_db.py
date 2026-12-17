"""Create the PostgreSQL database, tables and dummy data.

    python init_db.py            create database and tables, seed only if empty
    python init_db.py --reset    drop all tables, recreate and reseed

Schema changes are managed with Alembic (`alembic upgrade head`). This script
remains the quickest way to stand up a fresh development database; it stamps
Alembic at head afterwards so migrations stay usable.
"""
import re
import sys

from sqlalchemy import create_engine, func, inspect, select, text, update

from app import models_all  # noqa: F401  (registers every table, LMS included)
from app.db import Base, SessionLocal, database_name, engine, server_url
from app.models import User
from seed import ADMIN_EMAIL, seed


# Role names used before the Academy merge. They carry no permissions in the current code.
LEGACY_ROLES = {"admin": "SuperAdmin", "user": "Employee"}


def _stamp_alembic() -> None:
    """Mark the schema as being at the latest migration."""
    try:
        from alembic import command
        from alembic.config import Config
    except ImportError:
        print("Alembic is not installed; skipping the version stamp.")
        return
    from pathlib import Path
    ini = Path(__file__).resolve().parent / "alembic.ini"
    if not ini.exists():
        return
    try:
        command.stamp(Config(str(ini)), "head")
        print("Stamped Alembic at head.")
    except Exception as exc:  # pragma: no cover - informational only
        print(f"Could not stamp Alembic: {exc}")


def upgrade_with_alembic() -> bool:
    """Bring a database that Alembic already manages up to the latest migration BEFORE create_all runs.
    Otherwise create_all would add new tables first and the migration that creates them would fail.
    Returns True if migrations were applied."""
    if "alembic_version" not in inspect(engine).get_table_names():
        return False
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    command.upgrade(Config(str(Path(__file__).resolve().parent / "alembic.ini")), "head")
    print("Applied database migrations.")
    return True


def normalise_legacy_roles(db) -> int:
    """Rename the old 'admin'/'user' roles so existing accounts keep working."""
    changed = 0
    for old, new in LEGACY_ROLES.items():
        changed += db.execute(update(User).where(User.role == old).values(role=new)).rowcount or 0
    db.commit()
    return changed


def widen_role_column() -> bool:
    """Version 2 stored roles in a 20-character column; the current models use 40."""
    cols = {c["name"]: c for c in inspect(engine).get_columns("users")}
    length = getattr(cols["role"]["type"], "length", None) if "role" in cols else None
    if length is not None and length < 40:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ALTER COLUMN role TYPE VARCHAR(40)"))
        return True
    return False


def _flatten(items) -> list:
    out = []
    for item in items:
        out.extend(_flatten(item) if isinstance(item, list) else [item])
    return out


def _describe(d) -> str:
    kind = d[0]
    if kind == "add_table":
        return f"missing table {d[1].name}"
    if kind == "add_column":
        return f"missing column {d[2]}.{d[3].name}"
    if kind == "add_index":
        return f"missing index {d[1].name}"
    if kind in ("modify_type", "modify_nullable", "modify_default"):
        return f"column {d[2]}.{d[3]} is defined differently"
    return kind.replace("_", " ") + " " + " ".join(str(x) for x in d[1:3] if isinstance(x, str))


def schema_differences() -> list:
    """What the database lacks compared with the application's models (empty = identical)."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    with engine.connect() as conn:
        return _flatten(compare_metadata(MigrationContext.configure(conn), Base.metadata))


def main(reset: bool) -> None:
    name = database_name()
    if not re.fullmatch(r"[A-Za-z0-9_]{1,64}", name):      # it is placed inside a SQL statement
        raise SystemExit(f"Unsafe database name {name!r}: use letters, digits and underscores.")
    server = create_engine(server_url(), isolation_level="AUTOCOMMIT")
    with server.connect() as conn:
        if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}).scalar():
            conn.execute(text(f"CREATE DATABASE \"{name}\" ENCODING 'UTF8' TEMPLATE template0"))
    if reset:
        Base.metadata.drop_all(engine)
        print("Dropped existing tables.")
    if not reset:
        upgrade_with_alembic()
    Base.metadata.create_all(engine)   # only adds tables that are missing; never alters existing ones
    fresh = False
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)) == 0:
            seed(db)
            fresh = True
            print("Seeded dummy data.")
            print(f"Admin sign-in: {ADMIN_EMAIL} (password from ADMIN_PASSWORD in .env, or the default in the README)")
            print("Demo users sign in with their email and DEMO_USER_PASSWORD, e.g. alex.mwangi@example.com")
        else:
            print("Data already present. Use --reset to start again (this erases it).")
            fixed = normalise_legacy_roles(db)
            if fixed:
                print(f"Updated {fixed} account(s) from the old 'admin'/'user' roles to the current roles.")
            if widen_role_column():
                print("Widened users.role to 40 characters.")
    if fresh:
        _stamp_alembic()
    else:
        differences = schema_differences()
        if not differences:
            _stamp_alembic()
        else:
            print("\nWARNING: this database was created by an older version and does not match the application:")
            for d in differences[:8]:
                print("  -", _describe(d))
            if len(differences) > 8:
                print(f"  ... and {len(differences) - 8} more")
            print("It was NOT marked as up to date. Back it up, then either point DB_NAME in .env at a new\n"
                  "database and run this script again, or run `python init_db.py --reset` (erases all data).")
    print(f"Database '{name}' is ready.")


if __name__ == "__main__":
    main("--reset" in sys.argv)
