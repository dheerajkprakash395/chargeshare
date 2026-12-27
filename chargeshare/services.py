"""Business logic shared across blueprints: formatting, cost estimation,
distance, availability checks, booking validation and simulated payments.
"""
import math
import secrets
from datetime import datetime, timedelta

from .extensions import db
from .models import DAY_NAMES, Booking

ACTIVE_BOOKING_STATUSES = ("pending", "approved")


# --------------------------------------------------------------------------
# Formatting helpers
# --------------------------------------------------------------------------
def inr(value):
    """Format a number with Indian digit grouping, e.g. 1,23,456.78 -> ₹1,23,456.78."""
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        value = 0.0
    negative = value < 0
    value = abs(value)
    whole, _, frac = f"{value:.2f}".partition(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        whole = ",".join(groups + [last3])
    out = f"₹{whole}.{frac}"
    return f"-{out}" if negative else out


def clock(t):
    """12-hour clock string for a time object, e.g. 6:00 AM."""
    if t is None:
        return ""
    return t.strftime("%I:%M %p").lstrip("0")


def pretty_date(d):
    if d is None:
        return ""
    return d.strftime("%a, %d %b %Y")


def short_date(d):
    if d is None:
        return ""
    return d.strftime("%d %b %Y")


def pretty_datetime(dt):
    if dt is None:
        return ""
    return dt.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")


def parse_date(value):
    return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()


def parse_time(value):
    value = (value or "").strip()
    if len(value) == 5:
        value += ":00"
    return datetime.strptime(value, "%H:%M:%S").time()


def minutes_between(start, end):
    return (end.hour * 60 + end.minute) - (start.hour * 60 + start.minute)


def duration_label(start, end):
    mins = minutes_between(start, end)
    h, m = divmod(max(mins, 0), 60)
    if h and m:
        return f"{h}h {m}m"
    if h:
        return f"{h} hour{'s' if h > 1 else ''}"
    return f"{m} min"


# --------------------------------------------------------------------------
# Geo + cost helpers
# --------------------------------------------------------------------------
def haversine_km(lat1, lng1, lat2, lng2):
    """Great-circle distance between two coordinates in kilometres."""
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(min(1.0, a)))


def estimate_cost(energy_kwh, price_per_kwh):
    """Estimated charging cost = energy required (kWh) x listed price per kWh."""
    return round(float(energy_kwh) * float(price_per_kwh), 2)


# --------------------------------------------------------------------------
# Availability + booking validation
# --------------------------------------------------------------------------
def overlapping_bookings(charger_id, booking_date, start, end, exclude_booking_id=None):
    q = Booking.query.filter(
        Booking.charger_id == charger_id,
        Booking.booking_date == booking_date,
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
    )
    if exclude_booking_id is not None:
        q = q.filter(Booking.id != exclude_booking_id)
    return [b for b in q.all() if b.start_time < end and b.end_time > start]


def has_booking_overlap(charger_id, booking_date, start, end):
    return bool(overlapping_bookings(charger_id, booking_date, start, end))


def slot_available(charger, booking_date, start, end):
    """True when the charger is active, open on that weekday and the slot is free."""
    if not charger.is_active:
        return False
    if booking_date.weekday() not in charger.day_list:
        return False
    if minutes_between(start, end) < 30:
        return False
    if start < charger.available_from or end > charger.available_to:
        return False
    return not has_booking_overlap(charger.id, booking_date, start, end)


def validate_booking_request(charger, date_str, start_str, end_str, energy_raw):
    """Validate a booking request. Returns (errors, cleaned_data)."""
    errors = []
    d = s = e = energy = None

    try:
        d = parse_date(date_str)
    except (ValueError, TypeError):
        errors.append("Please choose a valid booking date.")
    try:
        s = parse_time(start_str)
        e = parse_time(end_str)
    except (ValueError, TypeError):
        errors.append("Please choose valid start and end times.")
    try:
        energy = float(energy_raw)
        if math.isnan(energy) or math.isinf(energy):
            raise ValueError
    except (TypeError, ValueError):
        errors.append("Enter the estimated energy required in kWh.")
        energy = None

    if not charger.is_active:
        errors.append("This charger listing is currently unavailable.")

    if d is not None:
        today = datetime.now().date()
        if d < today:
            errors.append("Booking date cannot be in the past.")
        elif d > today + timedelta(days=90):
            errors.append("Bookings can be made at most 90 days in advance.")

    if d is not None and s is not None and e is not None:
        minutes = minutes_between(s, e)
        if minutes <= 0:
            errors.append("End time must be after the start time.")
        else:
            if d.weekday() not in charger.day_list:
                errors.append(f"This charger is not available on {DAY_NAMES[d.weekday()]}s.")
            if s < charger.available_from or e > charger.available_to:
                errors.append(
                    "Bookings must fall within the host's schedule "
                    f"({clock(charger.available_from)} – {clock(charger.available_to)})."
                )
            if minutes < 30:
                errors.append("Minimum booking duration is 30 minutes.")
            if energy is not None:
                if energy <= 0:
                    errors.append("Energy required must be greater than 0 kWh.")
                max_energy = round(minutes / 60.0 * charger.power_kw, 2)
                if energy > max_energy + 1e-6:
                    errors.append(
                        f"{energy:g} kWh is more than this charger can deliver in the selected "
                        f"slot (max {max_energy:g} kWh at {charger.power_kw:g} kW)."
                    )
                if energy > 200:
                    errors.append(
                        "Energy required looks too high for a single home charging session (max 200 kWh)."
                    )
            if not errors and has_booking_overlap(charger.id, d, s, e):
                errors.append(
                    "That slot overlaps with an existing booking. Please choose another time."
                )

    return errors, {"date": d, "start": s, "end": e, "energy": energy}


def create_booking(charger, ev_owner, booking_date, start, end, energy_kwh, note=""):
    booking = Booking(
        charger=charger,
        ev_owner=ev_owner,
        booking_date=booking_date,
        start_time=start,
        end_time=end,
        energy_kwh=round(energy_kwh, 2),
        estimated_cost=estimate_cost(energy_kwh, charger.price_per_kwh),
        status="pending",
        payment_status="unpaid",
        note=(note or "").strip()[:280] or None,
    )
    db.session.add(booking)
    db.session.commit()
    return booking


# --------------------------------------------------------------------------
# Simulated payment gateway (prototype / test mode)
# --------------------------------------------------------------------------
def generate_payment_ref():
    return "TXN" + datetime.now().strftime("%y%m%d") + secrets.token_hex(3).upper()


def mark_booking_paid(booking, method="UPI"):
    booking.payment_status = "paid"
    booking.payment_method = method
    booking.payment_ref = generate_payment_ref()
    booking.paid_at = datetime.now()
