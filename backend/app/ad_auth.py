"""Active Directory sign-in (LDAP simple bind with the user principal name).

Configuration (environment): AD_SERVER, AD_PORT, AD_DOMAIN (suffix such as @example.com),
AD_USE_SSL (true for LDAPS, normally with AD_PORT=636).
"""
import base64
import logging
import os

from ldap3 import NONE, SIMPLE, Connection, Server
from ldap3.core.exceptions import LDAPException

logger = logging.getLogger(__name__)

# No defaults: the server and domain come from the environment (.env), never from the code.
AD_SERVER = os.getenv("AD_SERVER", "").strip()
AD_DOMAIN = os.getenv("AD_DOMAIN", "").strip()
AD_PORT = int(os.getenv("AD_PORT", "389"))
AD_USE_SSL = os.getenv("AD_USE_SSL", "false").lower() in ("1", "true", "yes")


def authenticate(username, password):
    if not username or not password:
        return {"success": False, "message": "Username and password are required."}

    if not AD_SERVER or not AD_DOMAIN:
        logger.error("Active Directory is not configured: set AD_SERVER and AD_DOMAIN")
        return {"success": False, "unavailable": True, "message": "Authentication service unavailable."}

    username = username.strip()
    if "@" in username:
        return {"success": False, "message": "Enter username without the domain suffix."}

    server = Server(AD_SERVER, port=AD_PORT, use_ssl=AD_USE_SSL, get_info=NONE, connect_timeout=5)
    connection = None
    try:
        # Bind using the AD User Principal Name.
        connection = Connection(server, user=username + AD_DOMAIN, password=password,
                                authentication=SIMPLE, auto_bind=True, raise_exceptions=True,
                                receive_timeout=10)
        # Same encoding as the PHP implementation.
        encoded_user = base64.b64encode(base64.b64encode(username.encode("utf-8"))).decode("ascii")
        return {"success": True, "message": "Authentication successful.",
                "username": username, "user": encoded_user}
    except LDAPException as exc:
        # Bad credentials and an unreachable server both land here; tell them apart from the type.
        kind = type(exc).__name__
        logger.warning("LDAP authentication failed: %s", kind)
        if kind in ("LDAPSocketOpenError", "LDAPSocketReceiveError", "LDAPSessionTerminatedByServerError",
                    "LDAPSocketSendError", "LDAPMaximumRetriesError", "LDAPServerPoolExhaustedError"):
            return {"success": False, "unavailable": True, "message": "Authentication service unavailable."}
        return {"success": False, "message": "Invalid username or password."}
    except Exception as exc:
        logger.error("Unexpected authentication error: %s", type(exc).__name__)
        return {"success": False, "unavailable": True, "message": "Authentication service unavailable."}
    finally:
        if connection is not None:
            connection.unbind()
