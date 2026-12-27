"""Administrator routes: dashboard, users, listings, bookings and complaints."""
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, g, render_template, request, url_for

from .extensions import db
from .helpers import redirect_back, role_required
from .models import (
    BOOKING_STATUSES,
    COMPLAINT_STATUSES,
    ROLES,
    Booking,
    Charger,
    Complaint,
    User,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@role_required("admin")
def dashboard():
    users = User.query.all()
    chargers = Charger.query.all()
    bookings = Booking.query.order_by(Booking.created_at.desc()).all()
    complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()

    role_counts = {role: sum(1 for u in users if u.role == role) for role in ROLES}
    status_counts = {s: sum(1 for b in bookings if b.status == s) for s in BOOKING_STATUSES}
    total_bookings = len(bookings)
    status_breakdown = [
        {
            "status": s,
            "count": status_counts[s],
            "pct": round(status_counts[s] * 100 / total_bookings) if total_bookings else 0,
        }
        for s in BOOKING_STATUSES
    ]

    today = date.today()
    days = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        count = sum(1 for b in bookings if b.created_at.date() == day)
        days.append({"label": day.strftime("%a"), "date": day.strftime("%d %b"), "count": count})
    max_day = max((d["count"] for d in days), default=0) or 1
    for item in days:
        item["pct"] = round(item["count"] * 100 / max_day)

    charger_stats = []
    for charger in chargers:
        c_bookings = [b for b in bookings if b.charger_id == charger.id]
        charger_stats.append(
            {
                "charger": charger,
                "bookings": len(c_bookings),
                "completed": sum(1 for b in c_bookings if b.status == "completed"),
                "revenue": round(
                    sum(
                        b.estimated_cost
                        for b in c_bookings
                        if b.status == "completed" and b.payment_status == "paid"
                    ),
                    2,
                ),
            }
        )
    charger_stats.sort(key=lambda row: (row["bookings"], row["revenue"]), reverse=True)

    stats = {
        "users": len(users),
        "ev_owners": role_counts["ev_owner"],
        "hosts": role_counts["homeowner"],
        "admins": role_counts["admin"],
        "suspended_users": sum(1 for u in users if not u.is_active),
        "listings": len(chargers),
        "active_listings": sum(1 for c in chargers if c.is_active),
        "bookings": total_bookings,
        "completed": status_counts["completed"],
        "pending": status_counts["pending"],
        "open_complaints": sum(1 for c in complaints if c.status != "resolved"),
        "gross_paid": round(sum(b.estimated_cost for b in bookings if b.payment_status == "paid"), 2),
        "completed_value": round(
            sum(
                b.estimated_cost
                for b in bookings
                if b.status == "completed" and b.payment_status == "paid"
            ),
            2,
        ),
    }

    # Recent platform activity feed (newest first)
    activity = []
    for b in bookings[:8]:
        activity.append(
            {
                "when": b.created_at,
                "icon": "bi-calendar2-plus",
                "tone": "accent",
                "text": f"{b.ev_owner.name} requested booking #{b.id} at {b.charger.title}",
                "url": None,
            }
        )
    for u in sorted(users, key=lambda x: x.created_at, reverse=True)[:6]:
        activity.append(
            {
                "when": u.created_at,
                "icon": "bi-person-plus",
                "tone": "info",
                "text": f"{u.name} joined as {u.role_label}",
                "url": None,
            }
        )
    for c in complaints[:6]:
        activity.append(
            {
                "when": c.created_at,
                "icon": "bi-flag",
                "tone": "warn",
                "text": f"{c.user.name} raised a complaint: “{c.subject}”",
                "url": url_for("admin.complaints"),
            }
        )
    activity.sort(key=lambda item: item["when"], reverse=True)

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        role_counts=role_counts,
        status_breakdown=status_breakdown,
        days=days,
        recent_bookings=bookings[:6],
        recent_users=sorted(users, key=lambda x: x.created_at, reverse=True)[:5],
        recent_complaints=complaints[:4],
        top_chargers=charger_stats[:5],
        activity=activity[:9],
        total_bookings=total_bookings,
    )


@bp.route("/users")
@role_required("admin")
def users():
    q = (request.args.get("q") or "").strip()
    role = (request.args.get("role") or "all").strip()
    if role not in ("all",) + ROLES:
        role = "all"

    all_users = User.query.order_by(User.created_at.desc()).all()
    role_counts = {r: sum(1 for u in all_users if u.role == r) for r in ROLES}

    shown = all_users
    if role != "all":
        shown = [u for u in shown if u.role == role]
    if q:
        needle = q.lower()
        shown = [
            u
            for u in shown
            if needle in (u.name or "").lower()
            or needle in (u.email or "").lower()
            or needle in (u.phone or "").lower()
        ]

    return render_template(
        "admin/users.html",
        users=shown,
        q=q,
        role=role,
        role_counts=role_counts,
        total=len(all_users),
    )


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@role_required("admin")
def user_toggle(user_id):
    user = db.session.get(User, user_id)
    if user is None:
        abort(404)

    if user.id == g.user.id:
        flash("You cannot suspend your own administrator account.", "warning")
    elif user.role == "admin":
        flash("Administrator accounts cannot be suspended.", "warning")
    else:
        user.is_active = not user.is_active
        db.session.commit()
        if user.is_active:
            flash(f"{user.name}'s account has been reactivated.", "success")
        else:
            flash(
                f"{user.name}'s account has been suspended. They can no longer log in or receive bookings.",
                "info",
            )
    return redirect_back(url_for("admin.users"))


@bp.route("/listings")
@role_required("admin")
def listings():
    q = (request.args.get("q") or "").strip().lower()
    state = (request.args.get("state") or "all").strip()
    if state not in ("all", "active", "inactive"):
        state = "all"

    all_chargers = Charger.query.order_by(Charger.created_at.desc()).all()
    counts = {
        "all": len(all_chargers),
        "active": sum(1 for c in all_chargers if c.is_active),
        "inactive": sum(1 for c in all_chargers if not c.is_active),
    }

    shown = all_chargers
    if state == "active":
        shown = [c for c in shown if c.is_active]
    elif state == "inactive":
        shown = [c for c in shown if not c.is_active]
    if q:
        shown = [
            c
            for c in shown
            if q in " ".join([c.title, c.city, c.address, c.owner.name, c.owner.email]).lower()
        ]

    return render_template("admin/listings.html", chargers=shown, q=q, state=state, counts=counts)


@bp.route("/chargers/<int:charger_id>/toggle", methods=["POST"])
@role_required("admin")
def charger_toggle(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404)

    charger.is_active = not charger.is_active
    db.session.commit()
    if charger.is_active:
        flash(f"“{charger.title}” has been re-activated on the marketplace.", "success")
    else:
        flash(f"“{charger.title}” has been suspended and hidden from search.", "info")
    return redirect_back(url_for("admin.listings"))


@bp.route("/bookings")
@role_required("admin")
def bookings():
    status = (request.args.get("status") or "all").strip()
    if status not in ("all",) + BOOKING_STATUSES:
        status = "all"
    q = (request.args.get("q") or "").strip().lower()

    all_bookings = Booking.query.order_by(Booking.created_at.desc()).all()
    counts = {"all": len(all_bookings)}
    for value in BOOKING_STATUSES:
        counts[value] = sum(1 for b in all_bookings if b.status == value)

    shown = all_bookings if status == "all" else [b for b in all_bookings if b.status == status]
    if q:
        shown = [
            b
            for b in shown
            if q
            in " ".join(
                [b.charger.title, b.charger.city, b.ev_owner.name, b.ev_owner.email, b.charger.owner.name]
            ).lower()
        ]

    return render_template(
        "admin/bookings.html",
        bookings=shown,
        status=status,
        counts=counts,
        q=q,
        tabs=("all",) + BOOKING_STATUSES,
        total_value=round(sum(b.estimated_cost for b in shown), 2),
    )


@bp.route("/complaints")
@role_required("admin")
def complaints():
    status = (request.args.get("status") or "all").strip()
    if status not in ("all",) + COMPLAINT_STATUSES:
        status = "all"

    all_complaints = Complaint.query.order_by(Complaint.created_at.desc()).all()
    counts = {"all": len(all_complaints)}
    for value in COMPLAINT_STATUSES:
        counts[value] = sum(1 for c in all_complaints if c.status == value)

    shown = all_complaints if status == "all" else [c for c in all_complaints if c.status == status]
    return render_template(
        "admin/complaints.html",
        complaints=shown,
        status=status,
        counts=counts,
        tabs=("all",) + COMPLAINT_STATUSES,
    )


@bp.route("/complaints/<int:complaint_id>/respond", methods=["POST"])
@role_required("admin")
def complaint_update(complaint_id):
    complaint = db.session.get(Complaint, complaint_id)
    if complaint is None:
        abort(404)

    new_status = (request.form.get("status") or "").strip()
    response_text = (request.form.get("admin_response") or "").strip()

    if new_status not in COMPLAINT_STATUSES:
        flash("Please choose a valid complaint status.", "danger")
        return redirect_back(url_for("admin.complaints"))

    final_response = response_text or complaint.admin_response
    if new_status == "resolved" and not (final_response and final_response.strip()):
        flash("Please write a response before marking this complaint as resolved.", "danger")
        return redirect_back(url_for("admin.complaints"))

    complaint.status = new_status
    complaint.admin_response = final_response
    now = datetime.now()
    complaint.updated_at = now
    complaint.resolved_at = now if new_status == "resolved" else None
    db.session.commit()

    flash(
        f"Complaint #{complaint.id} updated — status: {new_status.replace('_', ' ')}.",
        "success",
    )
    return redirect_back(url_for("admin.complaints"))
