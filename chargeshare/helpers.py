"""Auth/session helpers and Jinja template registration."""
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

from flask import abort, flash, g, redirect, request, session, url_for

from .extensions import db
from .models import (
    CONNECTOR_TYPES,
    DAY_NAMES,
    ROLE_LABELS,
    ROLES,
    Booking,
    Complaint,
    User,
)
from .services import (
    clock,
    duration_label,
    estimate_cost,
    inr,
    pretty_date,
    pretty_datetime,
    short_date,
)


def load_current_user():
    """Run before every request; puts the logged-in user on flask.g.user."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is None:
        return
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        session.clear()
        if user is not None:
            flash("Your account has been suspended. Please contact the administrator.", "danger")
        return
    g.user = user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            flash("Please log in to continue.", "warning")
            target = request.full_path.rstrip("?") if request.query_string else request.path
            return redirect(url_for("auth.login", next=target))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def dashboard_url(user=None):
    user = user or g.get("user")
    if user is None:
        return url_for("main.home")
    if user.role == "admin":
        return url_for("admin.dashboard")
    if user.role == "homeowner":
        return url_for("owner.dashboard")
    return url_for("bookings.mine")


def redirect_back(default):
    """Redirect to the previous page when it belongs to this site, else to `default`."""
    referrer = request.referrer
    if referrer and referrer.startswith(request.host_url):
        return redirect(referrer)
    return redirect(default)


def is_safe_next(target):
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


def register_template_helpers(app):
    @app.context_processor
    def inject_globals():
        user = g.get("user")
        pending_nav_count = 0
        open_complaints_nav = 0
        if user is not None and user.role == "homeowner":
            ids = [c.id for c in user.chargers]
            if ids:
                pending_nav_count = Booking.query.filter(
                    Booking.charger_id.in_(ids), Booking.status == "pending"
                ).count()
        elif user is not None and user.role == "admin":
            open_complaints_nav = Complaint.query.filter(Complaint.status != "resolved").count()
        return dict(
            current_user=user,
            role_labels=ROLE_LABELS,
            connector_types=CONNECTOR_TYPES,
            day_names=DAY_NAMES,
            pending_nav_count=pending_nav_count,
            open_complaints_nav=open_complaints_nav,
            current_year=datetime.now().year,
        )

    app.jinja_env.filters["inr"] = inr
    app.jinja_env.filters["clock"] = clock
    app.jinja_env.filters["pretty_date"] = pretty_date
    app.jinja_env.filters["short_date"] = short_date
    app.jinja_env.filters["datetime"] = pretty_datetime
    app.jinja_env.globals["estimate_cost"] = estimate_cost
    app.jinja_env.globals["duration_label"] = duration_label
