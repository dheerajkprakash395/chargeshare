"""Authentication, profile and support/complaint routes."""
import re

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for
from sqlalchemy import func

from .extensions import db
from .helpers import dashboard_url, is_safe_next, login_required
from .models import Booking, Complaint, User

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{10,15}$")


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.get("user") is not None:
        return redirect(dashboard_url())

    form = {"name": "", "email": "", "phone": "", "role": "ev_owner"}
    requested_role = request.args.get("role")
    if requested_role in ("ev_owner", "homeowner"):
        form["role"] = requested_role

    if request.method == "POST":
        form = {
            "name": (request.form.get("name") or "").strip(),
            "email": (request.form.get("email") or "").strip().lower(),
            "phone": (request.form.get("phone") or "").strip(),
            "role": (request.form.get("role") or "ev_owner").strip(),
        }
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm_password") or ""

        errors = []
        if len(form["name"]) < 2:
            errors.append("Please enter your full name.")
        elif len(form["name"]) > 100:
            errors.append("Name must be 100 characters or fewer.")
        if not EMAIL_RE.match(form["email"]):
            errors.append("Please enter a valid email address.")
        elif User.query.filter(func.lower(User.email) == form["email"]).first():
            errors.append("An account with this email already exists. Try logging in instead.")
        if form["phone"] and not PHONE_RE.match(form["phone"]):
            errors.append("Please enter a valid phone number (10–15 digits).")
        if form["role"] not in ("ev_owner", "homeowner"):
            errors.append("Please choose an account type.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm:
            errors.append("Passwords do not match.")

        if errors:
            for message in errors:
                flash(message, "danger")
            return render_template("auth/register.html", form=form, errors=errors), 400

        user = User(
            name=form["name"],
            email=form["email"],
            phone=form["phone"] or None,
            role=form["role"],
        )
        user.set_password(password)
        db.session.add(user)
        db.session.commit()

        session.clear()
        session["user_id"] = user.id
        first_name = user.name.split()[0]
        flash(f"Welcome to ChargeShare, {first_name}! Your {user.role_label} account is ready.", "success")
        if user.role == "homeowner":
            flash("Next step: add your charging location so EV owners can start booking it.", "info")
        return redirect(dashboard_url(user))

    return render_template("auth/register.html", form=form, errors=[])


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.get("user") is not None:
        return redirect(dashboard_url())

    next_url = request.values.get("next", "")
    email = ""

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = User.query.filter(func.lower(User.email) == email).first()

        if user is None or not user.check_password(password):
            flash("Invalid email or password. Please try again.", "danger")
        elif not user.is_active:
            flash("Your account has been suspended. Please contact the administrator.", "danger")
        else:
            session.clear()
            session["user_id"] = user.id
            flash(f"Welcome back, {user.name.split()[0]}!", "success")
            if request.form.get("next") and is_safe_next(request.form.get("next")):
                return redirect(request.form.get("next"))
            return redirect(dashboard_url(user))

    return render_template("auth/login.html", next_url=next_url, email=email)


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.home"))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "details":
            name = (request.form.get("name") or "").strip()
            phone = (request.form.get("phone") or "").strip()
            errors = []
            if len(name) < 2:
                errors.append("Please enter your full name.")
            if phone and not PHONE_RE.match(phone):
                errors.append("Please enter a valid phone number (10–15 digits).")
            if errors:
                for message in errors:
                    flash(message, "danger")
            else:
                g.user.name = name
                g.user.phone = phone or None
                db.session.commit()
                flash("Profile updated successfully.", "success")
                return redirect(url_for("auth.profile"))

        elif action == "password":
            current = request.form.get("current_password") or ""
            new = request.form.get("new_password") or ""
            confirm = request.form.get("confirm_password") or ""
            errors = []
            if not g.user.check_password(current):
                errors.append("Your current password is incorrect.")
            if len(new) < 8:
                errors.append("New password must be at least 8 characters long.")
            if new != confirm:
                errors.append("New passwords do not match.")
            if new and new == current:
                errors.append("New password must be different from the current password.")
            if errors:
                for message in errors:
                    flash(message, "danger")
            else:
                g.user.set_password(new)
                db.session.commit()
                flash("Password changed successfully.", "success")
                return redirect(url_for("auth.profile"))

        return redirect(url_for("auth.profile"))

    own_bookings = []
    if g.user.role == "ev_owner":
        own_bookings = g.user.bookings.order_by(Booking.created_at.desc()).all()
    return render_template("auth/profile.html", own_bookings=own_bookings)


@bp.route("/support", methods=["GET", "POST"])
@login_required
def support():
    if request.method == "POST":
        subject = (request.form.get("subject") or "").strip()
        message = (request.form.get("message") or "").strip()
        booking_id = (request.form.get("booking_id") or "").strip()

        errors = []
        if len(subject) < 4:
            errors.append("Please enter a short subject (at least 4 characters).")
        if len(message) < 10:
            errors.append("Please describe the issue in at least 10 characters.")

        booking = None
        if booking_id:
            booking = db.session.get(Booking, int(booking_id)) if booking_id.isdigit() else None
            if booking is None or booking.ev_owner_id != g.user.id:
                errors.append("The selected booking could not be found in your account.")

        if errors:
            for item in errors:
                flash(item, "danger")
        else:
            complaint = Complaint(
                user_id=g.user.id,
                booking_id=booking.id if booking else None,
                subject=subject[:140],
                message=message[:2000],
            )
            db.session.add(complaint)
            db.session.commit()
            flash("Your report has been submitted. The administrator will review it shortly.", "success")
        return redirect(url_for("auth.support"))

    complaints = (
        Complaint.query.filter_by(user_id=g.user.id)
        .order_by(Complaint.created_at.desc())
        .all()
    )
    own_bookings = []
    if g.user.role == "ev_owner":
        own_bookings = g.user.bookings.order_by(Booking.created_at.desc()).all()
    return render_template("auth/support.html", complaints=complaints, own_bookings=own_bookings)
