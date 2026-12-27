"""EV owner booking actions: request, pay (test mode), cancel and rate."""
from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from .extensions import db
from .helpers import login_required, role_required
from .models import BOOKING_STATUSES, PAYMENT_METHODS, Booking, Charger, Rating
from .services import create_booking, inr, mark_booking_paid, validate_booking_request

bp = Blueprint("bookings", __name__)

TABS = ("all", "pending", "approved", "completed", "cancelled", "rejected")


@bp.route("/chargers/<int:charger_id>/book", methods=["POST"])
@role_required("ev_owner")
def create(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404)

    errors, data = validate_booking_request(
        charger,
        request.form.get("booking_date"),
        request.form.get("start_time"),
        request.form.get("end_time"),
        request.form.get("energy_kwh"),
    )
    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("main.charger_detail", charger_id=charger.id) + "#booking")

    booking = create_booking(
        charger,
        g.user,
        data["date"],
        data["start"],
        data["end"],
        data["energy"],
        note=request.form.get("note", ""),
    )
    flash(
        f"Booking request #{booking.id} sent to {charger.owner.name}. "
        f"Estimated charging cost: {inr(booking.estimated_cost)}. "
        "You can pay once the host approves your request.",
        "success",
    )
    return redirect(url_for("bookings.mine"))


@bp.route("/bookings")
@role_required("ev_owner")
def mine():
    status = (request.args.get("status") or "all").strip()
    if status not in TABS:
        status = "all"

    all_bookings = (
        Booking.query.filter(Booking.ev_owner_id == g.user.id)
        .order_by(Booking.created_at.desc())
        .all()
    )
    counts = {"all": len(all_bookings)}
    for value in BOOKING_STATUSES:
        counts[value] = sum(1 for b in all_bookings if b.status == value)

    if status == "all":
        shown = all_bookings
    else:
        shown = [b for b in all_bookings if b.status == status]

    return render_template(
        "bookings/mine.html",
        bookings=shown,
        status=status,
        counts=counts,
        tabs=TABS,
        payment_methods=PAYMENT_METHODS,
        total_spent=sum(b.estimated_cost for b in all_bookings if b.payment_status == "paid"),
    )


def _own_booking_or_404(booking_id):
    booking = db.session.get(Booking, booking_id)
    if booking is None:
        abort(404)
    if booking.ev_owner_id != g.user.id:
        abort(403)
    return booking


@bp.route("/bookings/<int:booking_id>/pay", methods=["POST"])
@role_required("ev_owner")
def pay(booking_id):
    booking = _own_booking_or_404(booking_id)

    if booking.status != "approved":
        flash("Only approved bookings can be paid. Please wait for the host to approve your request.", "warning")
        return redirect(url_for("bookings.mine"))
    if booking.payment_status == "paid":
        flash("This booking has already been paid.", "info")
        return redirect(url_for("bookings.mine"))

    method = (request.form.get("method") or "UPI").strip()
    if method not in PAYMENT_METHODS:
        method = "UPI"

    mark_booking_paid(booking, method)
    db.session.commit()

    flash(
        f"Payment of {inr(booking.estimated_cost)} successful (test mode via {method}). "
        f"Transaction reference: {booking.payment_ref}.",
        "success",
    )
    return redirect(url_for("bookings.mine"))


@bp.route("/bookings/<int:booking_id>/cancel", methods=["POST"])
@role_required("ev_owner")
def cancel(booking_id):
    booking = _own_booking_or_404(booking_id)

    if booking.status not in ("pending", "approved"):
        flash("This booking can no longer be cancelled.", "warning")
        return redirect(url_for("bookings.mine"))

    was_paid = booking.payment_status == "paid"
    booking.status = "cancelled"
    if was_paid:
        booking.payment_status = "refunded"
    db.session.commit()

    if was_paid:
        flash(
            f"Booking #{booking.id} cancelled. A simulated refund of {inr(booking.estimated_cost)} "
            "has been initiated to your original payment method.",
            "info",
        )
    else:
        flash(f"Booking #{booking.id} cancelled.", "info")
    return redirect(url_for("bookings.mine"))


@bp.route("/bookings/<int:booking_id>/rate", methods=["POST"])
@role_required("ev_owner")
def rate(booking_id):
    booking = _own_booking_or_404(booking_id)

    if booking.status != "completed":
        flash("You can only rate completed charging sessions.", "warning")
        return redirect(url_for("bookings.mine"))
    if booking.rating is not None:
        flash("You have already rated this booking.", "info")
        return redirect(url_for("bookings.mine"))

    try:
        stars = int(request.form.get("stars", "0"))
    except ValueError:
        stars = 0
    if not 1 <= stars <= 5:
        flash("Please select a rating between 1 and 5 stars.", "danger")
        return redirect(url_for("bookings.mine"))

    comment = (request.form.get("comment") or "").strip()[:500] or None
    db.session.add(
        Rating(
            booking=booking,
            charger_id=booking.charger_id,
            ev_owner_id=g.user.id,
            stars=stars,
            comment=comment,
        )
    )
    db.session.commit()
    flash(f"Thanks for rating {booking.charger.title} {stars}★. Your review is now live.", "success")
    return redirect(url_for("bookings.mine"))
