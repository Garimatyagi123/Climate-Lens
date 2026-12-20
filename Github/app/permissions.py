
from functools import wraps
from flask import abort
from flask_login import current_user, login_required

ROLE_PERMISSIONS = {
    "superadmin": {
        "manage_users", "manage_admins", "manage_datasets",
        "upload_datasets", "run_analysis", "view_all_experiments",
        "manage_settings", "view_audit_logs"
    },
    "admin": {
        "manage_users", "manage_datasets", "upload_datasets",
        "run_analysis", "view_all_experiments", "view_audit_logs"
    },
    "dataset_admin": {
        "manage_datasets", "upload_datasets"
    },
    "researcher": {
        "upload_datasets", "run_analysis"
    },
    "student": {
        "run_analysis"
    }
}


def has_permission(user, permission):
    return (
        user.is_authenticated
        and user.active
        and permission in ROLE_PERMISSIONS.get(user.role, set())
    )


def permission_required(permission):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if not has_permission(current_user, permission):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator


def roles_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if (
                not current_user.is_authenticated
                or not current_user.active
                or current_user.role not in roles
            ):
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator
