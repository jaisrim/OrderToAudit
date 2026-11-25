import json
from flask import has_request_context, request
from flask_login import current_user

from app.extensions import db
from app.models import AuditLog


def record_audit(
    action: str,
    entity_type: str,
    entity_id=None,
    entity_ref: str = "",
    details: str = "",
    old_values=None,
    new_values=None,
    user=None,
) -> AuditLog:
    """Write an immutable audit trail record for important transactions."""
    actor = user
    if actor is None and has_request_context() and current_user.is_authenticated:
        actor = current_user

    ip_address = ""
    if has_request_context():
        ip_address = request.headers.get("X-Forwarded-For", request.remote_addr or "")

    log = AuditLog(
        user_id=actor.id if actor else None,
        username=actor.username if actor else "system",
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        entity_ref=entity_ref,
        details=details,
        old_values=json.dumps(old_values, default=str) if old_values is not None else "",
        new_values=json.dumps(new_values, default=str) if new_values is not None else "",
        ip_address=ip_address,
    )
    db.session.add(log)
    return log
