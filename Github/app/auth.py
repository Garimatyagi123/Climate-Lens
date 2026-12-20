
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user, login_required

from . import db, limiter
from .models import User, AuditLog

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or len(password) < 10:
            flash(
                "Enter your name, email and a password of at least 10 characters.",
                "danger",
            )

        elif User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "danger")

        else:
            # Public registration cannot create administrator accounts.
            user = User(
                name=name,
                email=email,
                role="student",
                active=True,
            )
            user.set_password(password)

            db.session.add(user)
            db.session.flush()

            db.session.add(
                AuditLog(
                    user_id=user.id,
                    action="account_registered",
                    detail="Public student registration",
                )
            )

            db.session.commit()

            flash("Student account created. You can now sign in.", "success")
            return redirect(url_for("auth.login"))

    return render_template("auth.html", mode="register")


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute")
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and user.active and user.check_password(password):
            login_user(user)

            db.session.add(
                AuditLog(user_id=user.id, action="login")
            )
            db.session.commit()

            return redirect(url_for("main.dashboard"))

        flash("Invalid credentials or inactive account.", "danger")

    return render_template("auth.html", mode="login")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    db.session.add(
        AuditLog(user_id=current_user.id, action="logout")
    )
    db.session.commit()

    logout_user()
    return redirect(url_for("main.index"))

