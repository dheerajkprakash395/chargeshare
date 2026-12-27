"""Automated tests for the ChargeShare prototype."""
from datetime import date, timedelta

import pytest

from chargeshare import create_app
from chargeshare.extensions import db
from chargeshare.models import Booking, Charger, Complaint, Rating, User
from chargeshare.seed import seed_database
from chargeshare.services import estimate_cost, haversine_km, validate_booking_request


@pytest.fixture()
def app():
    application = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "AUTO_SEED": False,
            "SECRET_KEY": "test-secret",
        }
    )
    with application.app_context():
        seed_database()
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()


# ----------------------------------------------------------------- helpers
def login(client, email, password):
    return client.post(
        "/login", data={"email": email, "password": password}, follow_redirects=True
    )


def logout(client):
    return client.post("/logout", follow_redirects=True)


def charger_id(app, needle):
    with app.app_context():
        charger = Charger.query.filter(Charger.title.like(f"%{needle}%")).first()
        assert charger is not None, f"No charger matching {needle!r}"
        return charger.id


def base_charger_payload(**overrides):
    payload = {
        "title": "Test Charger – Palarivattom",
        "description": "A reliable test charger on a quiet street.",
        "address": "12 Test Lane, Palarivattom",
        "city": "Kochi",
        "state": "Kerala",
        "pincode": "682025",
        "connector_type": "Type 2 AC",
        "power_kw": "7.4",
        "price_per_kwh": "15",
        "available_from": "06:00",
        "available_to": "22:00",
        "available_days": ["0", "1", "2", "3", "4"],
        "instructions": "Ring the bell at the gate.",
        "lat": "9.999000",
        "lng": "76.305000",
        "is_active": "on",
    }
    payload.update(overrides)
    return payload


# ------------------------------------------------------------ public pages
def test_public_pages_render(client):
    for path in ["/", "/chargers", "/chargers?q=kakkanad", "/chargers?sort=price_asc"]:
        res = client.get(path)
        assert res.status_code == 200
        assert b"ChargeShare" in res.data

    home = client.get("/").get_data(as_text=True)
    assert "Find &amp; book" in home or "Find &" in home
    assert "Popular home chargers" in home

    res = client.get("/api/chargers")
    body = res.get_json()
    assert res.status_code == 200
    assert body["count"] == 8  # 9 listings seeded, 1 paused


def test_search_filters_and_map_api(app, client):
    res = client.get("/api/chargers?connector=CCS2+DC")
    items = res.get_json()["items"]
    assert len(items) == 1
    assert "Backwater" in items[0]["title"]

    items = client.get("/api/chargers?max_price=12").get_json()["items"]
    titles = " | ".join(item["title"] for item in items)
    assert "Fort Kochi" in titles and "Palarivattom" in titles
    assert "Aluva" not in titles and "Kakkanad" not in titles

    items = client.get("/api/chargers?q=kakkanad").get_json()["items"]
    assert len(items) == 1 and "Kakkanad" in items[0]["title"]

    # Distance search from Kakkanad with a 5 km radius
    items = client.get("/api/chargers?lat=10.0159&lng=76.3419&radius=5").get_json()["items"]
    titles = [item["title"] for item in items]
    assert any("Kakkanad" in t for t in titles)
    assert all(not any(city in t for city in ("Fort Kochi", "Aluva", "Vyttila")) for t in titles)
    assert all(item["distance"] is not None for item in items)

    # Availability filter: Aluva has a seeded pending booking +4 days 07:00-09:00
    day = date.today() + timedelta(days=4)
    aluva_id = charger_id(app, "Aluva")
    busy = client.get(f"/api/chargers/{aluva_id}/booked-slots?date={day.isoformat()}").get_json()
    assert len(busy["slots"]) == 1
    assert busy["slots"][0]["start"] == "07:00" and busy["slots"][0]["end"] == "09:00"

    blocked = client.get(f"/api/chargers?date={day.isoformat()}&start=07:00&end=09:00").get_json()["items"]
    assert all("Aluva" not in item["title"] for item in blocked)
    free = client.get(f"/api/chargers?date={day.isoformat()}&start=12:00&end=14:00").get_json()["items"]
    assert any("Aluva" in item["title"] for item in free)

    # Invalid date is ignored rather than crashing
    assert client.get("/api/chargers?date=not-a-date").status_code == 200


def test_charger_detail_shows_cost_estimate_form_for_ev_owner(app, client):
    cid = charger_id(app, "Kakkanad")
    res = client.get(f"/chargers/{cid}")
    text = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "Log in to book" in text

    login(client, "arjun@example.com", "Ev@12345")
    res = client.get(f"/chargers/{cid}")
    text = res.get_data(as_text=True)
    assert res.status_code == 200
    assert 'id="bookingForm"' in text
    assert "Estimated cost" in text
    assert 'data-price="14.0"' in text
    assert "Ravi Menon" in text and "Reviews" in text

    assert client.get("/chargers/99999").status_code == 404
    # paused listing is hidden from the public
    with app.app_context():
        paused_id = Charger.query.filter_by(is_active=False).first().id
    anon = app.test_client()
    assert anon.get(f"/chargers/{paused_id}").status_code == 404


# ------------------------------------------------------------------- auth
def test_registration_login_and_role_redirects(client):
    res = client.get("/register?role=homeowner")
    assert res.status_code == 200
    assert b"Homeowner" in res.data

    res = client.post(
        "/register",
        data={
            "name": "New Host",
            "email": "newhost@example.com",
            "phone": "9876543210",
            "role": "homeowner",
            "password": "Password@1",
            "confirm_password": "Password@1",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Host dashboard" in res.data
    assert client.get("/owner/").status_code == 200
    assert client.get("/admin/").status_code == 403

    logout(client)

    # Duplicate email (case-insensitive) is rejected
    res = client.post(
        "/register",
        data={
            "name": "Duplicate",
            "email": "NEWHOST@example.com",
            "role": "ev_owner",
            "password": "Password@1",
            "confirm_password": "Password@1",
        },
    )
    assert res.status_code == 400
    assert b"already exists" in res.data

    # Mismatched passwords / weak password rejected
    res = client.post(
        "/register",
        data={
            "name": "Weak User",
            "email": "weak@example.com",
            "role": "ev_owner",
            "password": "short",
            "confirm_password": "different",
        },
    )
    assert res.status_code == 400

    # Login works, wrong password fails
    res = login(client, "newhost@example.com", "Password@1")
    assert b"Host dashboard" in res.data
    logout(client)
    res = login(client, "newhost@example.com", "wrong-password")
    assert b"Invalid email or password" in res.data


def test_suspended_user_cannot_login(app, client):
    res = login(client, "rohit@example.com", "Ev@12345")
    assert res.status_code == 200
    assert b"suspended" in res.data.lower()
    assert client.get("/bookings").status_code == 302


def test_anonymous_users_are_redirected_to_login(client):
    res = client.get("/bookings")
    assert res.status_code == 302 and "/login" in res.headers["Location"]
    res = client.get("/owner/")
    assert res.status_code == 302 and "/login" in res.headers["Location"]
    res = client.get("/admin/")
    assert res.status_code == 302 and "/login" in res.headers["Location"]


# ----------------------------------------------------- full booking workflow
def test_full_booking_lifecycle(app, client):
    cid = charger_id(app, "Kakkanad")
    day = date.today() + timedelta(days=6)

    # 1. EV owner requests a booking
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(
        f"/chargers/{cid}/book",
        data={
            "booking_date": day.isoformat(),
            "start_time": "14:00",
            "end_time": "16:00",
            "energy_kwh": "10",
            "note": "Tata Nexon EV – test drive booking",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200

    with app.app_context():
        booking = Booking.query.filter_by(charger_id=cid, booking_date=day).first()
        assert booking is not None
        bid = booking.id
        assert booking.status == "pending"
        assert booking.payment_status == "unpaid"
        assert booking.energy_kwh == 10.0
        assert booking.estimated_cost == 140.0  # 10 kWh x Rs.14

    # 2. Host approves
    logout(client)
    login(client, "ravi@example.com", "Host@12345")
    client.post(f"/owner/bookings/{bid}/approve", follow_redirects=True)
    with app.app_context():
        booking = db.session.get(Booking, bid)
        assert booking.status == "approved"

    # Cannot complete before payment
    client.post(f"/owner/bookings/{bid}/complete", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, bid).status == "approved"

    # 3. EV owner pays in test mode
    logout(client)
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(f"/bookings/{bid}/pay", data={"method": "UPI"}, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        booking = db.session.get(Booking, bid)
        assert booking.payment_status == "paid"
        assert booking.payment_method == "UPI"
        assert booking.payment_ref and booking.payment_ref.startswith("TXN")
        assert booking.paid_at is not None

    # Paying again does nothing harmful
    client.post(f"/bookings/{bid}/pay", data={"method": "Card"}, follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, bid).payment_method == "UPI"

    # 4. Host marks completed
    logout(client)
    login(client, "ravi@example.com", "Host@12345")
    client.post(f"/owner/bookings/{bid}/complete", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, bid).status == "completed"

    # 5. EV owner rates the session
    logout(client)
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(
        f"/bookings/{bid}/rate",
        data={"stars": "5", "comment": "Great charger, very smooth experience."},
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        booking = db.session.get(Booking, bid)
        assert booking.rating is not None
        assert booking.rating.stars == 5
        assert booking.rating.comment == "Great charger, very smooth experience."
        assert Rating.query.filter_by(booking_id=bid).count() == 1

    # Duplicate rating is blocked
    client.post(f"/bookings/{bid}/rate", data={"stars": "1", "comment": "Changed mind"}, follow_redirects=True)
    with app.app_context():
        assert Rating.query.filter_by(booking_id=bid).count() == 1
        assert db.session.get(Booking, bid).rating.stars == 5


def test_booking_validation_and_conflicts(app, client):
    cid = charger_id(app, "Palarivattom")  # 3.3 kW, 07:00-21:00
    login(client, "arjun@example.com", "Ev@12345")
    future = date.today() + timedelta(days=2)
    with app.app_context():
        before = Booking.query.count()

    bad_requests = [
        {"booking_date": (date.today() - timedelta(days=1)).isoformat(), "start_time": "09:00", "end_time": "10:00", "energy_kwh": "1"},
        {"booking_date": future.isoformat(), "start_time": "06:00", "end_time": "07:30", "energy_kwh": "1"},  # too early
        {"booking_date": future.isoformat(), "start_time": "20:00", "end_time": "22:00", "energy_kwh": "1"},  # too late
        {"booking_date": future.isoformat(), "start_time": "10:00", "end_time": "10:15", "energy_kwh": "0.5"},  # < 30 min
        {"booking_date": future.isoformat(), "start_time": "11:00", "end_time": "10:00", "energy_kwh": "1"},  # reversed
        {"booking_date": future.isoformat(), "start_time": "10:00", "end_time": "11:00", "energy_kwh": "10"},  # > 3.3 kWh
        {"booking_date": future.isoformat(), "start_time": "10:00", "end_time": "11:00", "energy_kwh": "0"},  # zero energy
        {"booking_date": "not-a-date", "start_time": "10:00", "end_time": "11:00", "energy_kwh": "1"},
    ]
    for data in bad_requests:
        res = client.post(f"/chargers/{cid}/book", data=data, follow_redirects=True)
        assert res.status_code == 200
    with app.app_context():
        assert Booking.query.count() == before

    # Valid booking
    ok = {"booking_date": future.isoformat(), "start_time": "10:00", "end_time": "11:00", "energy_kwh": "2"}
    client.post(f"/chargers/{cid}/book", data=ok, follow_redirects=True)
    with app.app_context():
        created = Booking.query.filter_by(charger_id=cid, booking_date=future, status="pending").first()
        assert created is not None and created.estimated_cost == 20.0

    # Overlapping slot is rejected
    overlap = {"booking_date": future.isoformat(), "start_time": "10:30", "end_time": "11:30", "energy_kwh": "2"}
    client.post(f"/chargers/{cid}/book", data=overlap, follow_redirects=True)
    with app.app_context():
        assert Booking.query.filter_by(charger_id=cid, booking_date=future, status="pending").count() == 1

    # Adjacent slot is accepted
    adjacent = {"booking_date": future.isoformat(), "start_time": "11:00", "end_time": "12:00", "energy_kwh": "2"}
    client.post(f"/chargers/{cid}/book", data=adjacent, follow_redirects=True)
    with app.app_context():
        assert Booking.query.filter_by(charger_id=cid, booking_date=future, status="pending").count() == 2

    # Non-EV roles cannot book
    logout(client)
    login(client, "ravi@example.com", "Host@12345")
    res = client.post(f"/chargers/{cid}/book", data=adjacent)
    assert res.status_code == 403


def test_cost_estimate_and_distance_helpers():
    assert estimate_cost(20, 14) == 280.0
    assert estimate_cost(12.5, 13.5) == 168.75
    # Kochi (Kakkanad) to Aluva is roughly 10 km in a straight line
    distance = haversine_km(10.0159, 76.3419, 10.1070, 76.3520)
    assert 9 < distance < 12


def test_validate_booking_request_unit(app):
    with app.app_context():
        charger = Charger.query.filter(Charger.title.like("%Fort Kochi%")).first()  # 3.3 kW, 07:00-20:00
        day = date.today() + timedelta(days=3)
        errors, data = validate_booking_request(charger, day.isoformat(), "10:00", "12:00", "5")
        assert errors == []
        assert data["energy"] == 5.0
        errors, _ = validate_booking_request(charger, day.isoformat(), "10:00", "12:00", "20")
        assert any("more than this charger can deliver" in e for e in errors)


# -------------------------------------------------------- cancel + refunds
def test_cancel_and_refund_and_access_control(app, client):
    with app.app_context():
        arjun_paid = (
            Booking.query.join(Charger)
            .filter(Booking.ev_owner.has(User.email == "arjun@example.com"), Booking.status == "approved", Booking.payment_status == "paid")
            .first()
        )
        arjun_paid_id = arjun_paid.id
        pending_aluva = (
            Booking.query.join(Charger)
            .filter(Booking.status == "pending", Charger.title.like("%Aluva%"))
            .first()
        )
        pending_aluva_id = pending_aluva.id

    login(client, "meera@example.com", "Ev@12345")
    # Meera cannot touch Arjun's booking
    assert client.post(f"/bookings/{arjun_paid_id}/pay").status_code == 403
    assert client.post(f"/bookings/{arjun_paid_id}/cancel").status_code == 403
    assert client.post(f"/bookings/{arjun_paid_id}/rate", data={"stars": "1"}).status_code == 403
    # EV owner cannot open host/admin pages
    assert client.get("/owner/").status_code == 403
    assert client.get("/admin/").status_code == 403
    assert client.get("/owner/bookings").status_code == 403

    logout(client)
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(f"/bookings/{arjun_paid_id}/cancel", follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        booking = db.session.get(Booking, arjun_paid_id)
        assert booking.status == "cancelled"
        assert booking.payment_status == "refunded"

    # A cancelled booking cannot be cancelled again or rated
    client.post(f"/bookings/{arjun_paid_id}/cancel", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, arjun_paid_id).payment_status == "refunded"

    # Ravi cannot manage Suresh's pending booking
    logout(client)
    login(client, "ravi@example.com", "Host@12345")
    assert client.post(f"/owner/bookings/{pending_aluva_id}/approve").status_code == 403
    assert client.post(f"/owner/bookings/{pending_aluva_id}/reject").status_code == 403
    with app.app_context():
        assert db.session.get(Booking, pending_aluva_id).status == "pending"


# ------------------------------------------------------------ owner CRUD
def test_owner_can_create_edit_toggle_charger(app, client):
    login(client, "ravi@example.com", "Host@12345")
    assert client.get("/owner/chargers/new").status_code == 200

    payload = base_charger_payload()
    res = client.post("/owner/chargers/new", data=payload, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        charger = Charger.query.filter_by(title=payload["title"]).first()
        assert charger is not None
        cid = charger.id
        assert charger.available_days == "0,1,2,3,4"
        assert charger.power_kw == 7.4 and charger.price_per_kwh == 15.0
        assert charger.owner.email == "ravi@example.com"
    # New charger is visible in public search
    items = client.get("/api/chargers?q=Test+Charger").get_json()["items"]
    assert len(items) == 1

    # Invalid submissions are rejected without creating anything
    bad = base_charger_payload(title="Invalid Charger", available_days=[], price_per_kwh="0", lat="")
    res = client.post("/owner/chargers/new", data=bad)
    assert res.status_code == 400
    with app.app_context():
        assert Charger.query.filter_by(title="Invalid Charger").first() is None

    # Edit
    edit_payload = base_charger_payload(title="Updated Test Charger", price_per_kwh="16", power_kw="11")
    res = client.post(f"/owner/chargers/{cid}/edit", data=edit_payload, follow_redirects=True)
    assert res.status_code == 200
    with app.app_context():
        charger = db.session.get(Charger, cid)
        assert charger.title == "Updated Test Charger"
        assert charger.price_per_kwh == 16.0 and charger.power_kw == 11.0

    # Owner cannot edit someone else's charger
    with app.app_context():
        fort_id = Charger.query.filter(Charger.title.like("%Fort Kochi%")).first().id
    assert client.get(f"/owner/chargers/{fort_id}/edit").status_code == 403
    assert client.post(f"/owner/chargers/{fort_id}/toggle").status_code == 403

    # Pause listing -> hidden from public, still visible to owner
    client.post(f"/owner/chargers/{cid}/toggle")
    with app.app_context():
        assert db.session.get(Charger, cid).is_active is False
    anon = app.test_client()
    assert anon.get(f"/chargers/{cid}").status_code == 404
    assert client.get(f"/chargers/{cid}").status_code == 200
    assert client.get("/api/chargers?q=Updated+Test+Charger").get_json()["count"] == 0

    # Owner dashboard, bookings and earnings pages render
    for path in ["/owner/", "/owner/bookings", "/owner/bookings?status=pending", "/owner/earnings"]:
        res = client.get(path)
        assert res.status_code == 200


def test_owner_booking_actions_and_earnings(app, client):
    login(client, "ravi@example.com", "Host@12345")
    res = client.get("/owner/")
    text = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "Pending booking requests" in text and "Total earned" in text

    res = client.get("/owner/earnings")
    text = res.get_data(as_text=True)
    assert res.status_code == 200 and "Monthly earnings" in text

    with app.app_context():
        pending = Booking.query.join(Charger).filter(Charger.owner.has(User.email == "ravi@example.com"), Booking.status == "pending").first()
        pid = pending.id
    client.post(f"/owner/bookings/{pid}/reject", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, pid).status == "rejected"

    # Approved but unpaid booking cannot be completed (the seeded unpaid one belongs to Lakshmi)
    logout(client)
    login(client, "lakshmi@example.com", "Host@12345")
    with app.app_context():
        unpaid = Booking.query.join(Charger).filter(Charger.owner.has(User.email == "lakshmi@example.com"), Booking.status == "approved", Booking.payment_status == "unpaid").first()
        assert unpaid is not None
        uid = unpaid.id
    client.post(f"/owner/bookings/{uid}/complete", follow_redirects=True)
    with app.app_context():
        assert db.session.get(Booking, uid).status == "approved"


# ------------------------------------------------------------- admin panel
def test_admin_pages_and_moderation(app, client):
    login(client, "admin@chargeshare.in", "Admin@12345")
    for path in [
        "/admin/", "/admin/users", "/admin/users?role=homeowner&q=ravi", "/admin/listings",
        "/admin/listings?state=inactive", "/admin/bookings", "/admin/bookings?status=pending",
        "/admin/complaints", "/admin/complaints?status=open",
    ]:
        res = client.get(path)
        assert res.status_code == 200
    assert "Platform overview" in client.get("/admin/").get_data(as_text=True)

    with app.app_context():
        admin = User.query.filter_by(email="admin@chargeshare.in").first()
        admin_id = admin.id
        meera = User.query.filter_by(email="meera@example.com").first()
        meera_id = meera.id
        fort = Charger.query.filter(Charger.title.like("%Fort Kochi%")).first()
        fort_id = fort.id
        open_complaint = Complaint.query.filter_by(status="open").first()
        complaint_id = open_complaint.id

    # Admin cannot suspend self or another admin
    client.post(f"/admin/users/{admin_id}/toggle", follow_redirects=True)
    with app.app_context():
        assert db.session.get(User, admin_id).is_active is True

    # Suspend Meera -> she can no longer log in
    client.post(f"/admin/users/{meera_id}/toggle", follow_redirects=True)
    with app.app_context():
        assert db.session.get(User, meera_id).is_active is False
    other = app.test_client()
    res = login(other, "meera@example.com", "Ev@12345")
    assert b"suspended" in res.data.lower()
    assert other.get("/bookings").status_code == 302

    # Reactivate, then Meera can log in again
    client.post(f"/admin/users/{meera_id}/toggle", follow_redirects=True)
    res = login(other, "meera@example.com", "Ev@12345")
    assert other.get("/bookings").status_code == 200

    # Suspend a listing -> hidden from public search and detail
    client.post(f"/admin/chargers/{fort_id}/toggle", follow_redirects=True)
    anon = app.test_client()
    assert anon.get(f"/chargers/{fort_id}").status_code == 404
    assert all("Fort Kochi" not in item["title"] for item in anon.get("/api/chargers").get_json()["items"])
    client.post(f"/admin/chargers/{fort_id}/toggle", follow_redirects=True)
    assert anon.get(f"/chargers/{fort_id}").status_code == 200

    # Resolving a complaint requires a response
    client.post(
        f"/admin/complaints/{complaint_id}/respond",
        data={"status": "resolved", "admin_response": ""},
        follow_redirects=True,
    )
    with app.app_context():
        assert db.session.get(Complaint, complaint_id).status == "open"

    client.post(
        f"/admin/complaints/{complaint_id}/respond",
        data={"status": "resolved", "admin_response": "We have contacted the host and resolved the delay."},
        follow_redirects=True,
    )
    with app.app_context():
        complaint = db.session.get(Complaint, complaint_id)
        assert complaint.status == "resolved"
        assert complaint.resolved_at is not None
        assert "resolved the delay" in complaint.admin_response


# ---------------------------------------------------------- support module
def test_support_report_and_admin_response(app, client):
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(
        "/support",
        data={
            "subject": "Charger cable was tangled",
            "message": "The cable was tangled when I arrived, but the host helped me sort it out quickly.",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        complaint = Complaint.query.filter_by(subject="Charger cable was tangled").first()
        assert complaint is not None and complaint.status == "open"
        complaint_id = complaint.id

    logout(client)
    login(client, "admin@chargeshare.in", "Admin@12345")
    client.post(
        f"/admin/complaints/{complaint_id}/respond",
        data={"status": "in_review", "admin_response": "Thanks for reporting this — we are checking with the host."},
        follow_redirects=True,
    )

    logout(client)
    login(client, "arjun@example.com", "Ev@12345")
    res = client.get("/support")
    text = res.get_data(as_text=True)
    assert res.status_code == 200
    assert "Thanks for reporting this" in text
    assert "In review" in text


def test_profile_update_and_password_change(app, client):
    login(client, "arjun@example.com", "Ev@12345")
    res = client.post(
        "/profile",
        data={"action": "details", "name": "Arjun K Nair", "phone": "9847000000"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        user = User.query.filter_by(email="arjun@example.com").first()
        assert user.name == "Arjun K Nair" and user.phone == "9847000000"

    res = client.post(
        "/profile",
        data={
            "action": "password",
            "current_password": "Ev@12345",
            "new_password": "NewPass@2026",
            "confirm_password": "NewPass@2026",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    logout(client)
    res = login(client, "arjun@example.com", "NewPass@2026")
    assert b"Welcome back" in res.data


# ------------------------------------------------------ Vercel / DB config
def test_database_url_helpers_for_vercel(monkeypatch, tmp_path):
    from chargeshare import _engine_options, _normalise_mysql_url, _resolve_database_uri

    for key in ("DATABASE_URL", "POSTGRES_URL", "MYSQL_SSL_CA", "TIDB_HOST", "TIDB_PORT",
                "TIDB_USER", "TIDB_PASSWORD", "TIDB_DATABASE"):
        monkeypatch.delenv(key, raising=False)

    # Prisma/TiDB style URLs are translated to PyMySQL-friendly SSL flags
    url = _normalise_mysql_url("mysql+pymysql://u:p@host:4000/db?sslaccept=strict")
    assert url.drivername == "mysql+pymysql"
    assert "sslaccept" not in url.query
    assert url.query["ssl_verify_cert"] == "true"
    assert url.query["ssl_verify_identity"] == "true"

    # Backend pool settings for hosted MySQL
    options = _engine_options(url)
    assert options["pool_pre_ping"] is True
    assert options["pool_recycle"] == 280
    assert options["connect_args"]["charset"] == "utf8mb4"

    # A CA bundle from the environment replaces URL SSL flags
    monkeypatch.setenv("MYSQL_SSL_CA", "/etc/ssl/custom-ca.pem")
    url = _normalise_mysql_url("mysql+pymysql://u:p@host:4000/db?sslaccept=strict")
    assert "ssl_verify_cert" not in url.query
    assert _engine_options(url)["connect_args"]["ssl"]["ca"] == "/etc/ssl/custom-ca.pem"
    monkeypatch.delenv("MYSQL_SSL_CA")

    # Vercel TiDB Cloud Marketplace integration variables
    monkeypatch.setenv("TIDB_HOST", "gateway01.example.com")
    monkeypatch.setenv("TIDB_PORT", "4000")
    monkeypatch.setenv("TIDB_USER", "abc.root")
    monkeypatch.setenv("TIDB_PASSWORD", "p@ss/word")
    monkeypatch.setenv("TIDB_DATABASE", "chargeshare")
    uri = _resolve_database_uri(tmp_path, on_vercel=True)
    assert uri.drivername == "mysql+pymysql"
    assert uri.host == "gateway01.example.com" and uri.port == 4000
    assert uri.database == "chargeshare" and uri.username == "abc.root"
    assert uri.query["ssl_verify_cert"] == "true"

    # Without a database on Vercel, fall back to an ephemeral /tmp SQLite file
    for key in ("TIDB_HOST", "TIDB_PORT", "TIDB_USER", "TIDB_PASSWORD", "TIDB_DATABASE"):
        monkeypatch.delenv(key, raising=False)
    assert _resolve_database_uri(tmp_path, on_vercel=True) == "sqlite:////tmp/chargeshare.db"

    # Locally, SQLite still lives in the instance folder
    local_uri = str(_resolve_database_uri(tmp_path / "instance", on_vercel=False))
    assert local_uri.startswith("sqlite:///") and local_uri.endswith("/instance/chargeshare.db")

    # Static assets are served from public/static by Flask and Vercel's CDN
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("CHARGESHARE_INSTANCE_DIR", str(tmp_path / "instance"))
    with monkeypatch.context():
        app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
        assert app.config["SESSION_COOKIE_SECURE"] is True
        assert app.static_folder.replace("\\", "/").endswith("public/static")
        res = app.test_client().get("/static/css/style.css")
        assert res.status_code == 200 and "text/css" in res.content_type


def test_postgres_database_url_support(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from chargeshare import _engine_options, _resolve_database_uri

    for key in ("DATABASE_URL", "POSTGRES_URL", "TIDB_HOST"):
        monkeypatch.delenv(key, raising=False)

    # Vercel/Neon/Supabase URLs are routed through psycopg 3
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgres://user:secret@ep-cool-pooler.us-east-1.aws.neon.tech/chargeshare"
        "?sslmode=require&channel_binding=require&pgbouncer=true&connection_limit=1",
    )
    uri = _resolve_database_uri(tmp_path, on_vercel=True)
    assert uri.drivername == "postgresql+psycopg"
    assert uri.host == "ep-cool-pooler.us-east-1.aws.neon.tech"
    assert uri.database == "chargeshare"
    assert uri.query["sslmode"] == "require"
    assert uri.query["channel_binding"] == "require"
    assert "pgbouncer" not in uri.query and "connection_limit" not in uri.query

    options = _engine_options(uri)
    assert options["pool_pre_ping"] is True
    assert options["connect_args"]["connect_timeout"] == 10
    assert options["connect_args"]["prepare_threshold"] is None
    # The psycopg dialect imports cleanly and engine construction succeeds offline
    engine = create_engine(uri, **options)
    assert engine.dialect.name == "postgresql"
    engine.dispose()

    # postgresql:// and postgresql+psycopg2:// are converted too
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.example.com:5432/app")
    uri = _resolve_database_uri(tmp_path, on_vercel=True)
    assert uri.drivername == "postgresql+psycopg" and uri.port == 5432
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg2://u:p@db.example.com/app")
    assert _resolve_database_uri(tmp_path, on_vercel=True).drivername == "postgresql+psycopg"

    # Vercel Postgres integrations may expose POSTGRES_URL instead of DATABASE_URL
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("POSTGRES_URL", "postgresql://u:p@db.example.com/app")
    assert _resolve_database_uri(tmp_path, on_vercel=True).drivername == "postgresql+psycopg"
