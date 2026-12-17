"""Put a backup made by backup.py onto this machine (the database and the files).

    python restore.py var/backups/minet-20261202-120000 --yes

This REPLACES the data in the database named in .env (it refuses if the database already holds courses,
unless you add --replace-existing) and unpacks the files into STORAGE_ROOT. Stop the API and
the worker first. Afterwards it brings the database up to the latest schema (alembic upgrade head).
Needs the PostgreSQL client programs (see backup.py).
"""
import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

from app import config
from app.db import database_name
from backup import connection_args, pg_tool


def existing_courses() -> int:
    """How many courses this database already holds (0 when it is empty or the tables are not there yet)."""
    from sqlalchemy import text
    from app.db import engine
    try:
        with engine.connect() as conn:
            return int(conn.execute(text("SELECT COUNT(*) FROM lms_courses")).scalar() or 0)
    except Exception:  # noqa: BLE001  (no database or tables yet: nothing to protect)
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("backup", type=Path, help="a folder made by backup.py")
    parser.add_argument("--yes", action="store_true", help="confirm that the existing data may be replaced")
    parser.add_argument("--replace-existing", action="store_true",
                        help="go on even though this database already holds courses")
    options = parser.parse_args()

    dump, files = options.backup / "database.dump", options.backup / "storage.zip"
    if (options.backup / "database.sql").is_file() and not dump.is_file():
        sys.exit("This backup was made before Minet moved to PostgreSQL (it holds a MySQL dump). Load it into the old "
                 "MySQL database, then copy it across with: python tools/mysql_to_postgres.py --yes")
    if not dump.is_file() or not files.is_file():
        sys.exit(f"{options.backup} is not a Minet backup (database.dump and storage.zip are missing).")
    name, storage = database_name(), Path(config.STORAGE_ROOT)
    if not options.yes:
        sys.exit(f"This replaces the database '{name}' and the files in {storage}. Run again with --yes to go ahead.")

    held = existing_courses()
    if held and not options.replace_existing:
        sys.exit(f"The database '{name}' already holds {held} course(s). Restoring would erase them. If that is what "
                 "you want, run it again with --replace-existing (take a backup first: python backup.py).")

    args, env = connection_args()
    print(f"Database '{name}' ...")
    # --clean --if-exists drops what is there first, so the data is replaced rather than doubled.
    subprocess.run([pg_tool("pg_restore"), *args, "--clean", "--if-exists", "--no-owner", "--exit-on-error",
                    f"--dbname={name}", str(dump)], env=env, check=True)

    print(f"Files into {storage} ...")
    storage.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(files) as archive:
        root = storage.resolve()
        for member in archive.infolist():
            target = (storage / member.filename).resolve()
            if root not in target.parents and target != root:      # never write outside the storage folder
                sys.exit(f"Refusing an unsafe path in the backup: {member.filename}")
        archive.extractall(storage)
    print(f"  {len(archive.infolist())} files")

    print("Updating the database to the latest version ...")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True,
                   cwd=Path(__file__).resolve().parent)
    print("\nRestored. Start the API and the worker.")


if __name__ == "__main__":
    main()
