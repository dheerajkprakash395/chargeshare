"""Public pages: landing, charger search, charger detail and JSON APIs."""
from datetime import date, timedelta

from flask import Blueprint, abort, g, jsonify, redirect, render_template, request, url_for
from sqlalchemy import func

from .extensions import db
from .helpers import dashboard_url, login_required
from .models import Booking, Charger, User
from .services import haversine_km, parse_date, parse_time, slot_available

bp = Blueprint("main", __name__)

DEFAULT_CENTER = (9.998, 76.28)  # Kochi, Kerala
SORT_OPTIONS = (
    ("", "Recommended"),
    ("distance", "Nearest first"),
    ("price_asc", "Price: low to high"),
    ("price_desc", "Price: high to low"),
    ("rating", "Top rated"),
    ("power", "Fastest charger"),
)
RADIUS_OPTIONS = (5, 10, 25, 50, 100)


def _as_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):
        return None
    return number


def serialize_charger(charger, distance=None):
    return {
        "id": charger.id,
        "title": charger.title,
        "city": charger.city,
        "address": charger.address,
        "lat": charger.lat,
        "lng": charger.lng,
        "price_per_kwh": charger.price_per_kwh,
        "power_kw": charger.power_kw,
        "connector_type": charger.connector_type,
        "rating": charger.avg_rating,
        "rating_count": charger.rating_count,
        "distance": round(distance, 1) if distance is not None else None,
        "url": url_for("main.charger_detail", charger_id=charger.id),
    }


def search_chargers(args):
    """Filter, sort and annotate active chargers based on query-string params.

    Returns a list of dicts: {"charger": Charger, "distance": float | None}.
    """
    chargers = Charger.query.filter(Charger.is_active.is_(True)).all()

    q = (args.get("q") or "").strip().lower()
    city = (args.get("city") or "").strip().lower()
    connector = (args.get("connector") or "").strip()
    max_price = _as_float(args.get("max_price"))
    min_power = _as_float(args.get("min_power"))
    date_str = (args.get("date") or "").strip()
    start_str = (args.get("start") or "").strip()
    end_str = (args.get("end") or "").strip()
    lat = _as_float(args.get("lat"))
    lng = _as_float(args.get("lng"))
    radius = _as_float(args.get("radius"))
    sort = (args.get("sort") or "").strip()

    has_coords = lat is not None and lng is not None
    if lat is not None and not (-90 <= lat <= 90):
        has_coords = False
    if lng is not None and not (-180 <= lng <= 180):
        has_coords = False

    booking_day = start = end = None
    try:
        if date_str:
            booking_day = parse_date(date_str)
    except ValueError:
        booking_day = None
    if booking_day is not None and start_str and end_str:
        try:
            start = parse_time(start_str)
            end = parse_time(end_str)
        except ValueError:
            start = end = None

    results = []
    for charger in chargers:
        if q:
            haystack = " ".join(
                filter(None, [charger.title, charger.city, charger.address, charger.connector_type, charger.description])
            ).lower()
            if q not in haystack:
                continue
        if city and charger.city.lower() != city:
            continue
        if connector and charger.connector_type != connector:
            continue
        if max_price is not None and charger.price_per_kwh > max_price:
            continue
        if min_power is not None and charger.power_kw < min_power:
            continue
        if booking_day is not None:
            if booking_day.weekday() not in charger.day_list:
                continue
            if start is not None and end is not None and not slot_available(charger, booking_day, start, end):
                continue

        distance = haversine_km(lat, lng, charger.lat, charger.lng) if has_coords else None
        if distance is not None and radius is not None and radius > 0 and distance > radius:
            continue
        results.append({"charger": charger, "distance": distance})

    if sort == "price_asc":
        results.sort(key=lambda r: (r["charger"].price_per_kwh, r["charger"].avg_rating * -1))
    elif sort == "price_desc":
        results.sort(key=lambda r: -r["charger"].price_per_kwh)
    elif sort == "power":
        results.sort(key=lambda r: -r["charger"].power_kw)
    elif sort == "rating":
        results.sort(key=lambda r: (-r["charger"].avg_rating, -r["charger"].rating_count))
    elif sort == "distance" and has_coords:
        results.sort(key=lambda r: r["distance"])
    elif has_coords:
        results.sort(key=lambda r: r["distance"])
    else:
        results.sort(key=lambda r: (-r["charger"].avg_rating, -r["charger"].rating_count, r["charger"].price_per_kwh))

    return results


@bp.route("/")
def home():
    active = Charger.query.filter(Charger.is_active.is_(True)).all()
    featured = sorted(active, key=lambda c: (-c.avg_rating, -c.rating_count, c.price_per_kwh))[:3]
    stats = {
        "chargers": len(active),
        "cities": len({c.city for c in active}),
        "hosts": User.query.filter_by(role="homeowner", is_active=True).count(),
        "sessions": Booking.query.filter_by(status="completed").count(),
    }
    return render_template("index.html", featured=featured, stats=stats)


@bp.route("/dashboard")
@login_required
def dashboard():
    return redirect(dashboard_url())


@bp.route("/chargers")
def chargers():
    results = search_chargers(request.args)
    all_cities = sorted({c.city for c in Charger.query.filter(Charger.is_active.is_(True)).all()})

    lat = _as_float(request.args.get("lat"))
    lng = _as_float(request.args.get("lng"))
    has_coords = lat is not None and lng is not None and -90 <= lat <= 90 and -180 <= lng <= 180
    if has_coords:
        center = (lat, lng)
    elif results:
        center = (
            sum(r["charger"].lat for r in results) / len(results),
            sum(r["charger"].lng for r in results) / len(results),
        )
    else:
        center = DEFAULT_CENTER

    points = [serialize_charger(r["charger"], r["distance"]) for r in results]
    clean_args = {k: v for k, v in request.args.items() if k not in ("lat", "lng", "radius") and v}
    clear_location_url = url_for("main.chargers", **clean_args)
    return render_template(
        "main/chargers.html",
        results=results,
        cities=all_cities,
        points=points,
        center=center,
        has_coords=has_coords,
        clear_location_url=clear_location_url,
        sort_options=SORT_OPTIONS,
        radius_options=RADIUS_OPTIONS,
        today_iso=date.today().isoformat(),
        max_date_iso=(date.today() + timedelta(days=90)).isoformat(),
    )


@bp.route("/chargers/<int:charger_id>")
def charger_detail(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        abort(404)

    user = g.get("user")
    is_owner = user is not None and user.id == charger.owner_id
    is_admin = user is not None and user.role == "admin"
    if not charger.is_active and not (is_owner or is_admin):
        abort(404)

    reviews = sorted(charger.ratings, key=lambda r: r.created_at, reverse=True)
    today = date.today()
    return render_template(
        "main/charger_detail.html",
        charger=charger,
        reviews=reviews,
        point=serialize_charger(charger),
        is_owner=is_owner,
        is_admin=is_admin,
        today_iso=today.isoformat(),
        max_date_iso=(today + timedelta(days=90)).isoformat(),
    )


@bp.route("/api/chargers")
def api_chargers():
    results = search_chargers(request.args)
    items = [serialize_charger(r["charger"], r["distance"]) for r in results]
    return jsonify(count=len(items), items=items)


@bp.route("/api/chargers/<int:charger_id>/booked-slots")
def api_booked_slots(charger_id):
    charger = db.session.get(Charger, charger_id)
    if charger is None:
        return jsonify(error="Charger not found"), 404
    try:
        day = parse_date(request.args.get("date"))
    except ValueError:
        return jsonify(error="Invalid date"), 400

    bookings = (
        Booking.query.filter(
            Booking.charger_id == charger.id,
            Booking.booking_date == day,
            Booking.status.in_(("pending", "approved")),
        )
        .order_by(Booking.start_time)
        .all()
    )
    slots = [
        {
            "start": b.start_time.strftime("%H:%M"),
            "end": b.end_time.strftime("%H:%M"),
            "label": f"{b.start_time.strftime('%I:%M %p').lstrip('0')} – {b.end_time.strftime('%I:%M %p').lstrip('0')}",
            "status": b.status,
        }
        for b in bookings
    ]
    return jsonify(date=day.isoformat(), weekday=day.weekday(), charger_id=charger.id, slots=slots)
