"""Homeowner / charger owner routes: listings, booking requests and earnings."""
import re
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .extensions import db
from .helpers import redirect_back, role_required
from .models import BOOKING_STATUSES, CONNECTOR_TYPES, Booking, Charger
from .services import inr, parse_time

bp = Blueprint("owner", __name__, url_prefix="/owner")

FORM_VALUE_KEYS = (
    "title", "description", "address", "city", "state", "pincode", "connector_type",
    "power_kw", "price_per_kwh", "available_from", "available_to", "instructions", "lat", "lng",
)
DAY_OPTIONS = [
    (0, "Mon"), (1, "Tue"), (2, "Wed"), (3, "Thu"), (4, "Fri"), (5, "Sat"), (6, "Sun"),
]
BOOKING_TABS = ("all", "pending", "approved", "completed", "rejected", "cancelled")


def _values_from_charger(charger):
    return {
        "title": charger.title,
        "description": charger.description or "",
        "address": charger.address,
        "city": charger.city,
        "state": charger.state or "",
        "pincode": charger.pincode or "",
        "connector_type": charger.connector_type,
        "power_kw": f"{charger.power_kw:g}",
        "price_per_kwh": f"{charger.price_per_kwh:g}",
        "available_from": charger.available_from.strftime("%H:%M"),
        "available_to": charger.available_to.strftime("%H:%M"),
        "instructions": charger.instructions or "",
        "lat": f"{charger.lat:.6f}",
        "lng": f"{charger.lng:.6f}",
    }


def _values_from_form(form):
    return {key: (form.get(key) or "").strip() for key in FORM_VALUE_KEYS}


def _selected_days_from_form(form):
    days = []
    for value in form.getlist("available_days"):
        if str(value).isdigit() and 0 <= int(value) <= 6:
            days.append(int(value))
    return sorted(set(days))


def _validate_charger_form(form):
    errors = []
    values = _values_from_form(form)

    if not 3 <= len(values["title"]) <= 120:
        errors.append("Title must be between 3 and 120 characters.")
    if len(values["description"]) > 600:
        errors.append("Description must be 600 characters or fewer.")
    if not 5 <= len(values["address"]) <= 200:
        errors.append("Please enter a full address (at least 5 characters).")
    if not 2 <= len(values["city"]) <= 80:
        errors.append("Please enter the city or town.")
    if len(values["state"]) > 80:
        errors.append("State must be 80 characters or fewer.")
    if values["pincode"] and not re.fullmatch(r"\d{6}", values["pincode"]):
        errors.append("PIN code must be exactly 6 digits (or leave it blank).")
    if values["connector_type"] not in CONNECTOR_TYPES:
        errors.append("Please choose a valid connector type.")

    power_kw = None
    try:
        power_kw = float(values["power_kw"])
        if not 1.0 <= power_kw <= 100.0:
            errors.append("Charger power must be between 1 and 100 kW.")
            power_kw = None
    except ValueError:
        errors.append("Enter charger power in kW (for example 7.4).")

    price_per_kwh = None
    try:
        price_per_kwh = float(values["price_per_kwh"])
        if not 1.0 <= price_per_kwh <= 100.0:
            errors.append("Price per kWh must be between ₹1 and ₹100.")
            price_per_kwh = None
    except ValueError:
        errors.append("Enter a price per kWh (for example 14).")

    lat = lng = None
    try:
        lat = float(values["lat"])
        lng = float(values["lng"])
        if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
            raise ValueError
    except ValueError:
        lat = lng = None
        errors.append("Pick the charging location on the map (latitude and longitude are required).")

    available_from = available_to = None
    try:
        available_from = parse_time(values["available_from"])
        available_to = parse_time(values["available_to"])
        if available_from >= available_to:
            errors.append("Available-from time must be earlier than the available-to time.")
            available_from = available_to = None
    except ValueError:
        errors.append("Please set valid available-from and available-to times.")

    days = _selected_days_from_form(form)
    if not days:
        errors.append("Select at least one available day.")

    if len(values["instructions"]) > 400:
        errors.append("Charging instructions must be 400 characters or fewer.")

    cleaned = {
        **values,
        "description": values["description"] or None,
        "state": values["state"] or None,
        "pincode": values["pincode"] or None,
        "instructions": values["instructions"] or None,
        "power_kw": power_kw,
        "price_per_kwh": price_per_kwh,
        "lat": lat,
        "lng": lng,
        "available_from": available_from,
        "available_to": available_to,
        "available_days": ",".join(str(d) for d in days),
    }
    return errors, cleaned


def _render_form(charger, values, selected_days, errors=None, is_active=True):
    return render_template(
        "owner/charger_form.html",
        charger=charger,
        values=values,
        selected_days=selected_days,
        errors=errors or [],
        is_active=is_active,
        day_options=DAY_OPTIONS,
        map_center=(charger.lat, charger.lng) if charger else (9.998, 76.28),
    )


@bp.route("/")
@role_required("homeowner")
def dashboard():
    chargers = sorted(g.user.chargers, key=lambda c: c.created_at, reverse=True)
    ids = [c.id for c in chargers]
    all_bookings = (
        Booking.query.filter(Booking.charger_id.in_(ids)).order_by(Booking.created_at.desc()).all()
        if ids
        else []
    )
    today = date.today()
    pending_bookings = [b for b in all_bookings if b.status == "pending"]
    upcoming = sorted(
        [b for b in all_bookings if b.status == "approved" and b.booking_date >= today],
        key=lambda b: (b.booking_date, b.start_time),
    )
    awaiting_payment = [b for b in all_bookings if b.status == "approved" and b.payment_status == "unpaid"]
    completed_paid = [b for b in all_bookings if b.status == "completed" and b.payment_status == "paid"]

    return render_template(
        "owner/dashboard.html",
        chargers=chargers,
        active_listings=sum(1 for c in chargers if c.is_active),
        pending_bookings=pending_bookings,
        upcoming=upcoming[:5],
        awaiting_payment=awaiting_payment[:4],
        recent_bookings=all_bookings[:6],
        total_earned=round(sum(b.estimated_cost for b in completed_paid), 2),
        pending_payout=round(
            sum(b.estimated_cost for b in all_bookings if b.status == "approved" and b.payment_status == "paid"), 2
        ),
        completed_count=len(completed_paid),
    )


@bp.route("/chargers/new", methods=["GET", "POST"])
@role_required("homeowner")
def charger_new():
    default_values = {key: "" for key in FORM_VALUE_KEYS}
    default_values.update(
        {
            "connector_type": "Type 2 AC",
            "power_kw": "7.4",
            "price_per_kwh": "14",
            "available_from": "06:00",
            "available_to": "22:00",
        }
    )

    if request.method == "POST":
        errors, cleaned = _validate_charger_form(request.form)
        values = _values_from_form(request.form)
        selected_days = _selected_days_from_form(request.form)
        if errors:
            for message in errors:
                flash(message, "danger")
            return _render_form(None, values, selected_days, errors=errors), 400

        charger = Charger(owner_id=g.user.id, is_active=True, **cleaned)
        db.session.add(charger)
        db.session.commit()
        flash(
            f"“{charger.title}” is now live on ChargeShare. EV owners can start booking it.",
            "success",
        )
        return redirect(url_for("owner.dashboard"))

    return _render_form(None, default_values, list(range(7)))


@bp.route("/chargers/<int:charger_id>/edit", methods=["GET", "POST"])
@role_required("homeowner")
def charger_edit(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404)
    if charger.owner_id != g.user.id:
        abort(403)

    if request.method == "POST":
        errors, cleaned = _validate_charger_form(request.form)
        values = _values_from_form(request.form)
        selected_days = _selected_days_from_form(request.form)
        is_active = bool(request.form.get("is_active"))
        if errors:
            for message in errors:
                flash(message, "danger")
            return _render_form(charger, values, selected_days, errors=errors, is_active=is_active), 400

        for key, value in cleaned.items():
            setattr(charger, key, value)
        charger.is_active = is_active
        db.session.commit()
        flash("Charger listing updated.", "success")
        return redirect(url_for("owner.dashboard"))

    return _render_form(
        charger, _values_from_charger(charger), charger.day_list, is_active=charger.is_active
    )


@bp.route("/chargers/<int:charger_id>/toggle", methods=["POST"])
@role_required("homeowner")
def charger_toggle(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404)
    if charger.owner_id != g.user.id:
        abort(403)

    charger.is_active = not charger.is_active
    db.session.commit()
    if charger.is_active:
        flash(f"“{charger.title}” is now visible to EV owners.", "success")
    else:
        flash(
            f"“{charger.title}” has been paused and is hidden from search. "
            "Pending booking requests still need your attention.",
            "info",
        )
    return redirect_back(url_for("owner.dashboard"))


@bp.route("/bookings")
@role_required("homeowner")
def bookings():
    status = (request.args.get("status") or "all").strip()
    if status not in BOOKING_TABS:
        status = "all"

    ids = [c.id for c in g.user.chargers]
    all_bookings = (
        Booking.query.filter(Booking.charger_id.in_(ids)).order_by(Booking.created_at.desc()).all()
        if ids
        else []
    )
    counts = {"all": len(all_bookings)}
    for value in BOOKING_STATUSES:
        counts[value] = sum(1 for b in all_bookings if b.status == value)

    shown = all_bookings if status == "all" else [b for b in all_bookings if b.status == status]
    return render_template(
        "owner/bookings.html", bookings=shown, status=status, counts=counts, tabs=BOOKING_TABS
    )


@bp.route("/bookings/<int:booking_id>/<action>", methods=["POST"])
@role_required("homeowner")
def booking_action(booking_id, action):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        abort(404)
    if booking.charger.owner_id != g.user.id:
        abort(403)

    first_name = booking.ev_owner.name.split()[0]

    if action == "approve":
        if booking.status != "pending":
            flash("Only pending requests can be approved.", "warning")
        elif booking.booking_date < date.today():
            flash("This booking date has already passed, so it can no longer be approved.", "danger")
        else:
            booking.status = "approved"
            db.session.commit()
            flash(f"Booking #{booking.id} approved. {first_name} can now pay for the slot.", "success")
    elif action == "reject":
        if booking.status != "pending":
            flash("Only pending requests can be rejected.", "warning")
        else:
            booking.status = "rejected"
            db.session.commit()
            flash(f"Booking #{booking.id} rejected.", "info")
    elif action == "complete":
        if booking.status != "approved":
            flash("Only approved bookings can be marked as completed.", "warning")
        elif booking.payment_status != "paid":
            flash(
                "Payment for this booking is still pending. The EV owner must complete the "
                "simulated payment before you can mark it as completed.",
                "warning",
            )
        else:
            booking.status = "completed"
            db.session.commit()
            flash(
                f"Booking #{booking.id} marked as completed. "
                f"{inr(booking.estimated_cost)} has been added to your earnings.",
                "success",
            )
    else:
        abort(404)

    return redirect_back(url_for("owner.bookings"))


@bp.route("/earnings")
@role_required("homeowner")
def earnings():
    chargers = list(g.user.chargers)
    ids = [c.id for c in chargers]
    all_bookings = (
        Booking.query.filter(Booking.charger_id.in_(ids)).order_by(Booking.booking_date.desc()).all()
        if ids
        else []
    )
    completed_paid = [b for b in all_bookings if b.status == "completed" and b.payment_status == "paid"]
    approved_paid = [b for b in all_bookings if b.status == "approved" and b.payment_status == "paid"]

    total_earned = round(sum(b.estimated_cost for b in completed_paid), 2)
    pending_settlement = round(sum(b.estimated_cost for b in approved_paid), 2)
    today = date.today()
    this_month = round(
        sum(
            b.estimated_cost
            for b in completed_paid
            if b.booking_date.year == today.year and b.booking_date.month == today.month
        ),
        2,
    )
    avg_booking = round(total_earned / len(completed_paid), 2) if completed_paid else 0.0
    total_energy = round(sum(b.energy_kwh for b in completed_paid), 1)

    monthly_map = {}
    for b in completed_paid:
        key = (b.booking_date.year, b.booking_date.month)
        entry = monthly_map.setdefault(
            key,
            {"label": b.booking_date.strftime("%b %Y"), "total": 0.0, "count": 0, "energy": 0.0},
        )
        entry["total"] += b.estimated_cost
        entry["count"] += 1
        entry["energy"] += b.energy_kwh
    monthly = [
        dict(value, total=round(value["total"], 2), energy=round(value["energy"], 1))
        for _, value in sorted(monthly_map.items(), key=lambda kv: kv[0], reverse=True)
    ]
    max_monthly = max((m["total"] for m in monthly), default=0) or 1

    per_charger = []
    for charger in chargers:
        done = [b for b in completed_paid if b.charger_id == charger.id]
        upcoming_paid = [b for b in approved_paid if b.charger_id == charger.id]
        per_charger.append(
            {
                "charger": charger,
                "sessions": len(done),
                "energy": round(sum(b.energy_kwh for b in done), 1),
                "earned": round(sum(b.estimated_cost for b in done), 2),
                "pending": round(sum(b.estimated_cost for b in upcoming_paid), 2),
            }
        )
    per_charger.sort(key=lambda row: row["earned"], reverse=True)

    recent_payouts = sorted(
        completed_paid, key=lambda b: b.paid_at or b.created_at, reverse=True
    )[:8]

    return render_template(
        "owner/earnings.html",
        total_earned=total_earned,
        pending_settlement=pending_settlement,
        this_month=this_month,
        avg_booking=avg_booking,
        total_energy=total_energy,
        completed_count=len(completed_paid),
        monthly=monthly,
        max_monthly=max_monthly,
        per_charger=per_charger,
        recent_payouts=recent_payouts,
        chargers=chargers,
    )
