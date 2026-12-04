"""Opening a database created by an older version must not lock anyone out."""
from alembic.config import Config

from app.db import SessionLocal
from app.models import User
from init_db import normalise_legacy_roles


def test_legacy_v2_roles_are_converted_so_admins_keep_access():
    with SessionLocal() as db:
        old_admin = User(name="Legacy Admin", initials="LA", email="legacy.admin@example.com", role="admin")
        old_user = User(name="Legacy User", initials="LU", email="legacy.user@example.com", role="user")
        db.add_all([old_admin, old_user])
        db.commit()
        try:
            assert normalise_legacy_roles(db) >= 2
            db.refresh(old_admin), db.refresh(old_user)
            assert old_admin.role == "SuperAdmin" and old_user.role == "Employee"
        finally:
            db.delete(old_admin), db.delete(old_user)
            db.commit()


def test_alembic_config_accepts_a_url_encoded_password():
    """A password like CIA2026!! is stored as CIA2026%21%21; configparser must not choke on the '%'."""
    url = "mysql+pymysql://root:CIA2026%21%21@127.0.0.1:3306/innovation_hub?charset=utf8mb4"
    Config().set_main_option("sqlalchemy.url", url.replace("%", "%%"))   # the same escaping env.py applies
    source = open("migrations/env.py", encoding="utf-8").read()
    assert 'database_url().replace("%", "%%")' in source
