from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func

from app.decorators import roles_required
from app.extensions import db
from app.models import Role, User
from app.services.audit import record_audit

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.home"))

    if request.method == "POST":
        identifier = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter(
            (User.username == identifier) | (func.lower(User.email) == identifier.lower())
        ).first()

        if user and user.is_active and user.check_password(password):
            login_user(user)
            session["lang"] = user.preferred_lang or "en"
            record_audit(
                action="LOGIN",
                entity_type="User",
                entity_id=user.id,
                entity_ref=user.username,
                details=f"User {user.username} ({user.role_name}) signed in",
                user=user,
            )
            db.session.commit()
            next_url = request.args.get("next")
            return redirect(next_url or url_for("dashboard.home"))

        flash("Invalid username or password, or inactive account.", "danger")

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/set-lang/<lang>", methods=["POST"])
@login_required
def set_lang(lang: str):
    if lang in ("en", "ta"):
        session["lang"] = lang
        current_user.preferred_lang = lang
        db.session.commit()
    return redirect(request.referrer or url_for("dashboard.home"))


@auth_bp.route("/users", methods=["GET", "POST"])
@login_required
@roles_required("admin")
def manage_users():
    roles = Role.query.order_by(Role.id).all()
    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "toggle":
            uid = int(request.form.get("user_id", 0))
            u = db.session.get(User, uid)
            if u and u.id != current_user.id:
                u.is_active_account = not u.is_active_account
                record_audit(
                    action="UPDATE",
                    entity_type="User",
                    entity_id=u.id,
                    entity_ref=u.username,
                    details=f"Set active={u.is_active_account}",
                )
                db.session.commit()
                flash(f"Updated status for {u.username}.", "success")
            return redirect(url_for("auth.manage_users"))

        if action == "reset_password":
            uid = request.form.get("user_id", type=int)
            new_pwd = request.form.get("new_password", "")
            u = db.session.get(User, uid) if uid else None
            if not u or len(new_pwd) < 6:
                flash("Select a valid user and provide a password of at least 6 characters.", "danger")
            else:
                u.set_password(new_pwd)
                record_audit(
                    action="UPDATE",
                    entity_type="User",
                    entity_id=u.id,
                    entity_ref=u.username,
                    details=f"Password reset by admin for {u.username}",
                )
                db.session.commit()
                flash(f"Password updated for '{u.username}'.", "success")
            return redirect(url_for("auth.manage_users"))

        username = request.form.get("username", "").strip()
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip() or None
        password = request.form.get("password", "")
        role_id = request.form.get("role_id", type=int)

        if not username or not full_name or len(password) < 6 or not role_id:
            flash("Provide username, full name, role, and password (min 6 chars).", "danger")
        elif User.query.filter_by(username=username).first():
            flash(f"Username '{username}' already exists.", "danger")
        elif email and User.query.filter(func.lower(User.email) == email.lower()).first():
            flash(f"Email '{email}' is already registered to another user.", "danger")
        else:
            u = User(username=username, full_name=full_name, email=email, role_id=role_id)
            u.set_password(password)
            db.session.add(u)
            db.session.flush()
            record_audit(
                action="CREATE",
                entity_type="User",
                entity_id=u.id,
                entity_ref=u.username,
                details=f"Created user {u.username}",
            )
            db.session.commit()
            flash(f"User '{username}' created successfully.", "success")
            return redirect(url_for("auth.manage_users"))

    users = User.query.order_by(User.id).all()
    return render_template("auth/users.html", users=users, roles=roles)
