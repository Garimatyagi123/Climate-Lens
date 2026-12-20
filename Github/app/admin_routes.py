
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import login_required, current_user
from sqlalchemy import func

from . import db
from .models import User, AuditLog
from .permissions import roles_required

bp = Blueprint(
    "admin_management",
    __name__,
    url_prefix="/administration"
)

VALID_ROLES = {
    "admin",
    "dataset_admin",
    "researcher",
    "student"
}


@bp.route("/")
@login_required
@roles_required("superadmin", "admin")
def index():
    users = User.query.order_by(User.created_at.desc()).all()

    logs = (
        AuditLog.query
        .order_by(AuditLog.created_at.desc())
        .limit(50)
        .all()
    )

    role_counts = dict(
        db.session.query(User.role, func.count(User.id))
        .group_by(User.role)
        .all()
    )

    return render_template(
        "admin.html",
        users=users,
        logs=logs,
        role_counts=role_counts
    )


@bp.route("/create-user", methods=["POST"])
@login_required
@roles_required("superadmin", "admin")
def create_user():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    role = request.form.get("role", "").strip()

    if role not in VALID_ROLES:
        abort(400, "Invalid role.")

    if current_user.role == "admin" and role == "admin":
        abort(403)

    if not name or not email or len(password) < 12:
        flash("Enter all details and use a password of at least 12 characters.", "danger")
        return redirect(url_for("admin_management.index"))

    if User.query.filter_by(email=email).first():
        flash("An account with this email already exists.", "danger")
        return redirect(url_for("admin_management.index"))

    user = User(name=name, email=email, role=role)
    user.set_password(password)

    db.session.add(user)
    db.session.flush()

    db.session.add(AuditLog(
        user_id=current_user.id,
        action="user_created",
        detail=f"Created {role} account: {email}"
    ))

    db.session.commit()

    flash(f"{role.replace('_', ' ').title()} account created.", "success")
    return redirect(url_for("admin_management.index"))


@bp.route("/change-role/<int:user_id>", methods=["POST"])
@login_required
@roles_required("superadmin")
def change_role(user_id):
    user = db.session.get(User, user_id)
    new_role = request.form.get("role", "").strip()

    allowed_roles = VALID_ROLES | {"superadmin"}

    if not user or new_role not in allowed_roles:
        abort(400)

    if user.id == current_user.id and new_role != "superadmin":
        flash("You cannot remove your own Superadmin role.", "danger")
        return redirect(url_for("admin_management.index"))

    if user.role == "superadmin" and new_role != "superadmin":
        active_superadmins = User.query.filter_by(
            role="superadmin",
            active=True
        ).count()

        if active_superadmins <= 1 and user.active:
            flash("You cannot demote the last active Superadmin.", "danger")
            return redirect(url_for("admin_management.index"))

    old_role = user.role
    user.role = new_role

    db.session.add(AuditLog(
        user_id=current_user.id,
        action="role_changed",
        detail=f"{user.email}: {old_role} -> {new_role}"
    ))

    db.session.commit()

    flash("User role updated.", "success")
    return redirect(url_for("admin_management.index"))


@bp.route("/toggle-account/<int:user_id>", methods=["POST"])
@login_required
@roles_required("superadmin", "admin")
def toggle_account(user_id):
    user = db.session.get(User, user_id)

    if not user:
        abort(404)

    if user.id == current_user.id:
        flash("You cannot deactivate your own account.", "danger")
        return redirect(url_for("admin_management.index"))

    if current_user.role == "admin" and user.role in ("admin", "superadmin"):
        abort(403)

    if user.role == "superadmin" and user.active:
        active_superadmins = User.query.filter_by(
            role="superadmin",
            active=True
        ).count()

        if active_superadmins <= 1:
            flash("You cannot deactivate the last active Superadmin.", "danger")
            return redirect(url_for("admin_management.index"))

    user.active = not user.active

    db.session.add(AuditLog(
        user_id=current_user.id,
        action="account_status_changed",
        detail=f"{user.email}: active={user.active}"
    ))

    db.session.commit()

    flash("Account status updated.", "success")
    return redirect(url_for("admin_management.index"))
