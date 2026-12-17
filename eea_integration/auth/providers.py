import logging
import ldap
import flask
from eea.usersdb import UsersDB, UserNotFound

logger = logging.getLogger(__name__)


def _get_initial_ldap_data(user_id):
    ldap_user_info = get_ldap_user_info(user_id)
    if ldap_user_info is None:
        return None
    return {
        "name": ldap_user_info.get("full_name"),
        "institution": ldap_user_info.get("organisation"),
        "qualification": ldap_user_info.get("job_title"),
        "email": ldap_user_info.get("email"),
    }


def get_ldap_user_info(user_id):
    ldap_server = flask.current_app.config.get("EEA_LDAP_SERVER", "")
    users_db = UsersDB(ldap_server=ldap_server)
    try:
        return users_db.user_info(user_id)
    except UserNotFound:
        return None
    except ldap.INVALID_DN_SYNTAX:
        return None
