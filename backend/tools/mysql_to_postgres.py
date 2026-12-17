"""Copy every table of a MySQL/MariaDB Minet database into the PostgreSQL one, keeping ids.

    python tools/mysql_to_postgres.py --source-password "" [--source-db innovation_hub] [--yes]

The target is the database named in backend/.env (DB_*). It must be empty apart from the tables
init_db.py creates; tables that already hold rows are refused unless --replace is given. The source
is only read, never changed. Needs `pymysql` (pip install pymysql) for the old database.
"""
import argparse
import os
import sys
from pathlib import Path
from urllib.parse import quote_plus

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine, func, select, text  # noqa: E402

from app import models_all  # noqa: E402,F401  (registers every table)
from app.db import Base, database_name, engine  # noqa: E402

BATCH = 500


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source-host", default="127.0.0.1")
    ap.add_argument("--source-port", default="3306")
    ap.add_argument("--source-user", default="root")
    ap.add_argument("--source-password", default="")
    ap.add_argument("--source-db", default="innovation_hub")
    ap.add_argument("--replace", action="store_true", help="empty the target tables first")
    ap.add_argument("--yes", action="store_true")
    o = ap.parse_args()
    src = create_engine(f"mysql+pymysql://{o.source_user}:{quote_plus(o.source_password)}@{o.source_host}:"
                        f"{o.source_port}/{o.source_db}?charset=utf8mb4")
    if not o.yes:
        sys.exit(f"This copies {o.source_db} (MySQL) into {database_name()} (PostgreSQL). Add --yes to go on.")

    Base.metadata.create_all(engine)
    tables = list(Base.metadata.sorted_tables)
    # Tables point at each other in circles (a course and its files), so the rows cannot be loaded in an order
    # that always satisfies the foreign keys. A PostgreSQL administrator may load with them switched off; set
    # MINET_PG_ADMIN_URL (postgresql+psycopg://admin:...@host/dbname) to do that. Every key is still checked
    # afterwards by the constraints that stay in place.
    target = create_engine(os.environ["MINET_PG_ADMIN_URL"]) if os.getenv("MINET_PG_ADMIN_URL") else engine
    with src.connect() as s, target.begin() as t:
        if target is not engine:
            t.execute(text("SET session_replication_role = replica"))
        have = {r[0] for r in s.execute(text("SHOW TABLES"))}
        if o.replace:
            for table in reversed(tables):
                t.execute(table.delete())
        for table in tables:
            if table.name == "alembic_version":
                continue
            if t.scalar(select(func.count()).select_from(table)):
                sys.exit(f"{table.name} in the target already has rows. Use --replace to empty the target first.")
        total = 0
        for table in tables:
            if table.name == "alembic_version" or table.name not in have:
                continue
            cols = [c.name for c in table.columns]
            existing = {r[0] for r in s.execute(text(f"SHOW COLUMNS FROM `{table.name}`"))}
            use = [c for c in cols if c in existing]
            rows = s.execute(select(*[table.c[c] for c in use])).mappings()
            n = 0
            while True:
                chunk = [dict(r) for r in rows.fetchmany(BATCH)]
                if not chunk:
                    break
                t.execute(table.insert(), chunk)
                n += len(chunk)
            total += n
            print(f"  {table.name}: {n}")
        for table in tables:                 # next ids must continue after the copied ones
            for col in table.primary_key.columns:
                if col.autoincrement and col.type.python_type is int:
                    t.execute(text(
                        "SELECT setval(pg_get_serial_sequence(:t, :c), COALESCE((SELECT MAX(" + f'"{col.name}"'
                        + f') FROM "{table.name}"), 0) + 1, false)'), {"t": table.name, "c": col.name})
        extra = sorted(have - {t_.name for t_ in tables})
        if extra:
            print("Tables only in the old database (not copied):", ", ".join(extra))
        print(f"Copied {total} rows.")


if __name__ == "__main__":
    main()
