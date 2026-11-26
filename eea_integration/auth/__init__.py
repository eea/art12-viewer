from flask_security import Security
from flask_wtf.csrf import CSRFProtect

from .security import UserDatastore, current_user
from .providers import DebugAuthProvider
from .forms import EeaForgotPasswordForm
from .common import ugly_fix
from .auth import auth

csrf = CSRFProtect()


class Auth(object):
    def __init__(self, models, security_ext, homepage):
        self.models = models
        self.security_ext = security_ext
        self.homepage = homepage

    def init_app(self, app):
        if app.config.get("AUTH_DEBUG"):
            DebugAuthProvider().init_app(app)

        app.config.update(
            {
                "SECURITY_CONFIRMABLE": True,
                "SECURITY_POST_CONFIRM_VIEW": self.homepage,
                # New hashes use argon2; old ldap_salted_sha1 hashes are still
                # accepted and upgraded on the user's next local login.
                "SECURITY_PASSWORD_HASH": "argon2",
                "SECURITY_SEND_PASSWORD_CHANGE_EMAIL": False,
                "SECURITY_EMAIL_SUBJECT_REGISTER": (
                    "Please confirm your email address for "
                    "the Biological Diversity website"
                ),
                "SECURITY_MSG_EMAIL_CONFIRMED": (
                    (
                        "Your email has been confirmed. You can now log in by "
                        "clicking the link at the top."
                    ),
                    "success",
                ),
                "SECURITY_RECOVERABLE": True,
                "SECURITY_RESET_URL": "/auth/recover_password",
                "SECURITY_POST_LOGIN_VIEW": self.homepage,
                "SECURITY_MSG_PASSWORD_RESET": (
                    "You have successfully reset your password.",
                    "success",
                ),
                "SECURITY_FORGOT_PASSWORD_TEMPLATE": "auth/forgot_password.html",
                "SECURITY_RESET_PASSWORD_TEMPLATE": "auth/reset_password.html",
                "SECURITY_PASSWORD_SCHEMES": ["argon2", "ldap_salted_sha1"],
                "SECURITY_DEPRECATED_PASSWORD_SCHEMES": ["ldap_salted_sha1"],
                # No HMAC pre-hash: hashes must not depend on a
                # SECURITY_PASSWORD_SALT secret (none is configured).
                "SECURITY_PASSWORD_SINGLE_HASH": ["argon2", "ldap_salted_sha1"],
            }
        )
        Security.init_app(self.security_ext, app)
        security_state = app.extensions["security"]
        security_state.pwd_context.update(ldap_salted_sha1__salt_size=7)
        security_state.forgot_password_form = EeaForgotPasswordForm

        app.register_blueprint(auth)
        app.jinja_env.globals["AUTH_BLUEPRINT_INSTALLED"] = True
        app.jinja_env.filters["ugly_fix"] = ugly_fix
        csrf.init_app(app)
        auth.models = self.models
        auth.HOMEPAGE = self.homepage


import eea_integration.auth.views  # make sure views get registered
