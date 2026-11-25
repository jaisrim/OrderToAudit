from functools import wraps

from flask import abort, jsonify, request
from flask_login import current_user


def roles_required(*roles: str):
    """Enforce backend role-based authorization on routes and APIs."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required"}), 401
                from flask_login import login_manager

                return login_manager.unauthorized()
            if current_user.role_name not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Forbidden: insufficient role permissions"}), 403
                abort(403)
            return fn(*args, **kwargs)

        return wrapper

    return decorator
