"""Demo data seeder: users, chargers around Kochi, bookings, ratings, complaints."""
from datetime import date, datetime, timedelta

from .extensions import db
from .models import ALL_DAYS, Booking, Charger, Complaint, Rating, User


def _t(value):
    return datetime.strptime(value, "%H:%M").time()


def _user(name, email, phone, role, password, is_active=True):
    user = User(name=name, email=email, phone=phone, role=role, is_active=is_active)
    user.set_password(password)
    db.session.add(user)
    return user


def _charger(owner, **kw):
    charger = Charger(
        owner=owner,
        available_days=kw.pop("available_days", ALL_DAYS),
        is_active=kw.pop("is_active", True),
        available_from=_t(kw.pop("available_from", "06:00")),
        available_to=_t(kw.pop("available_to", "22:00")),
        **kw,
    )
    db.session.add(charger)
    return charger


def _booking(charger, ev, day_offset, start, end, energy, status, payment_status="unpaid",
             created_days_ago=1, payment_method=None, note=None, rating=None, rating_days_after=1):
    booking_day = date.today() + timedelta(days=day_offset)
    created = datetime.now() - timedelta(days=created_days_ago, hours=2)
    booking = Booking(
        charger=charger,
        ev_owner=ev,
        booking_date=booking_day,
        start_time=_t(start),
        end_time=_t(end),
        energy_kwh=energy,
        estimated_cost=round(energy * charger.price_per_kwh, 2),
        status=status,
        payment_status=payment_status,
        note=note,
        created_at=created,
        updated_at=created,
    )
    if payment_status == "paid":
        booking.payment_method = payment_method or "UPI"
        booking.payment_ref = "TXN" + (booking_day.strftime("%y%m%d")) + f"{abs(hash((charger.title, start, day_offset))) % (16 ** 6):06X}"
        booking.paid_at = created + timedelta(hours=3)
    if payment_status == "refunded":
        booking.payment_method = "UPI"
        booking.payment_ref = "TXN" + (booking_day.strftime("%y%m%d")) + f"{abs(hash((charger.title, start, day_offset))) % (16 ** 6):06X}"
        booking.paid_at = created + timedelta(hours=2)
    db.session.add(booking)
    if rating is not None:
        stars, comment = rating
        db.session.add(
            Rating(
                booking=booking,
                charger=charger,
                ev_owner=ev,
                stars=stars,
                comment=comment,
                created_at=datetime.now() - timedelta(days=max(day_offset * -1 - rating_days_after, 0)),
            )
        )
    return booking


def seed_database():
    """Create demo data if the database is empty. Returns True when data was added."""
    if User.query.first() is not None:
        return False

    # ------------------------------------------------------------------ users
    admin = _user("Anjali Verma", "admin@chargeshare.in", "9876500000", "admin", "Admin@12345")
    arjun = _user("Arjun Nair", "arjun@example.com", "9847012345", "ev_owner", "Ev@12345")
    meera = _user("Meera Krishnan", "meera@example.com", "9847054321", "ev_owner", "Ev@12345")
    _user("Rohit Sharma", "rohit@example.com", "9847099999", "ev_owner", "Ev@12345", is_active=False)

    ravi = _user("Ravi Menon", "ravi@example.com", "9895011122", "homeowner", "Host@12345")
    lakshmi = _user("Lakshmi Pillai", "lakshmi@example.com", "9895033344", "homeowner", "Host@12345")
    suresh = _user("Suresh Kumar", "suresh@example.com", "9895055566", "homeowner", "Host@12345")

    db.session.flush()

    # --------------------------------------------------------------- chargers
    kakkanad = _charger(
        ravi,
        title="Ravi's EV Point – Kakkanad",
        description="A shaded 7.4 kW Type 2 home charger beside the car porch, a short drive from Infopark and the Seaport–Airport Road. Ideal for a relaxed top-up while you work or shop nearby.",
        address="Pipeline Road, Kakkanad", city="Kochi", state="Kerala", pincode="682030",
        lat=10.0159, lng=76.3419, connector_type="Type 2 AC", power_kw=7.4, price_per_kwh=14.0,
        available_from="06:00", available_to="22:00",
        instructions="Drive in through the gate on the left. The wall box is mounted beside the covered porch — please call the host on arrival.",
    )
    palarivattom = _charger(
        ravi,
        title="Palarivattom Power Point",
        description="Budget-friendly 15A wall socket in a quiet residential lane near Palarivattom junction. Bring your own portable EVSE (ICCB) and charge at 3.3 kW.",
        address="Souhruda Road, Palarivattom", city="Kochi", state="Kerala", pincode="682025",
        lat=9.9990, lng=76.3050, connector_type="15A Wall Socket", power_kw=3.3, price_per_kwh=10.0,
        available_from="07:00", available_to="21:00",
        instructions="The socket is on the left wall of the car porch. Please bring your own 15A portable charger and keep the gate clear.",
    )
    vyttila = _charger(
        ravi,
        title="Vyttila Smart Charge",
        description="22 kW Type 2 AC charger at a home stay near Vyttila Mobility Hub. Great for a quick top-up before joining the NH Bypass.",
        address="Souhruda Road, Vyttila", city="Kochi", state="Kerala", pincode="682019",
        lat=9.9670, lng=76.3220, connector_type="Type 2 AC", power_kw=22.0, price_per_kwh=18.0,
        available_from="05:00", available_to="23:00",
        instructions="Park in bay 2 under the carport. The charger is on the right pillar; a Type 2 tethered cable is provided.",
    )
    fortkochi = _charger(
        lakshmi,
        title="Lakshmi's Home Station – Fort Kochi",
        description="Traditional Fort Kochi home with a 3.3 kW charging socket in the courtyard, a short walk from the Chinese Fishing Nets and Princess Street.",
        address="K.B. Jacob Road, Fort Kochi", city="Kochi", state="Kerala", pincode="682001",
        lat=9.9658, lng=76.2424, connector_type="15A Wall Socket", power_kw=3.3, price_per_kwh=11.0,
        available_from="07:00", available_to="20:00",
        instructions="Enter through the wooden gate; the socket is in the covered courtyard. Please bring your own portable EVSE.",
    )
    marinedrive = _charger(
        lakshmi,
        title="Marine Drive Charge Hub",
        description="7.4 kW Type 2 AC home charger a few minutes from Marine Drive walkway. Plenty of cafés and shops to visit while your EV charges.",
        address="Marine Drive Walkway, Ernakulam", city="Kochi", state="Kerala", pincode="682031",
        lat=9.9800, lng=76.2750, connector_type="Type 2 AC", power_kw=7.4, price_per_kwh=15.0,
        available_from="06:00", available_to="21:00",
        instructions="The charger is in the basement parking of the apartment. Inform the security that you have a ChargeShare booking.",
    )
    edappally = _charger(
        lakshmi,
        title="Green Drive Charger – Edappally",
        description="Fast 22 kW Type 2 AC charger in a gated carport near Edappally junction, close to Lulu Mall and the metro station.",
        address="Edappally Junction, near Lulu Mall", city="Kochi", state="Kerala", pincode="682024",
        lat=10.0250, lng=76.3080, connector_type="Type 2 AC", power_kw=22.0, price_per_kwh=18.0,
        available_from="06:00", available_to="22:00",
        available_days="1,2,3,4,5,6",
        instructions="Call the host 10 minutes before arrival so the gate can be opened. The charging bay fits compact cars and sedans comfortably.",
    )
    kalamassery = _charger(
        suresh,
        title="Backwater Charge – Kalamassery",
        description="30 kW CCS2 DC fast charger beside a private carport near CUSAT and Kalamassery town. Adds serious range in a single short stop.",
        address="CUSAT Road, Kalamassery", city="Kochi", state="Kerala", pincode="683104",
        lat=10.0560, lng=76.3200, connector_type="CCS2 DC", power_kw=30.0, price_per_kwh=22.0,
        available_from="00:00", available_to="23:59",
        instructions="Follow the green EV signs to the covered bay at the rear of the house. The DC gun is tethered to the unit.",
    )
    aluva = _charger(
        suresh,
        title="Aluva EV Corner",
        description="7.4 kW Type 2 AC home charger a short drive from Aluva railway station and the Shiva temple. Quiet street with easy parking.",
        address="Bank Junction, Aluva", city="Kochi", state="Kerala", pincode="683101",
        lat=10.1070, lng=76.3520, connector_type="Type 2 AC", power_kw=7.4, price_per_kwh=13.0,
        available_from="06:00", available_to="22:00",
        instructions="Park on the left side of the driveway. The charger is mounted on the wall facing the gate.",
    )
    _charger(
        suresh,
        title="Tripunithura Garden Charge",
        description="7.4 kW Type 2 AC charger in a leafy residential compound near Hill Palace, Tripunithura.",
        address="Hill Palace Road, Tripunithura", city="Kochi", state="Kerala", pincode="682301",
        lat=9.9430, lng=76.3350, connector_type="Type 2 AC", power_kw=7.4, price_per_kwh=12.0,
        available_from="06:00", available_to="20:00",
        is_active=False,
        instructions="Currently paused while the driveway is being re-laid.",
    )

    db.session.flush()

    # --------------------------------------------------------------- bookings
    # Completed, paid and rated
    _booking(kakkanad, arjun, -6, "10:00", "12:00", 14, "completed", "paid",
             created_days_ago=8, payment_method="UPI",
             note="Tata Nexon EV – arriving with about 30% charge.",
             rating=(5, "Clean setup, shaded parking and a very helpful host. The Type 2 cable clicked in on the first try."))
    _booking(fortkochi, meera, -12, "14:00", "16:00", 6, "completed", "paid",
             created_days_ago=14, payment_method="Card",
             note="MG ZS EV – slow top-up while exploring Fort Kochi.",
             rating=(4, "Easy to find and walkable from the beach. Charging was steady at 3.3 kW. Carry your own portable charger."))
    _booking(marinedrive, arjun, -2, "08:00", "10:00", 12, "completed", "paid",
             created_days_ago=4, payment_method="Netbanking",
             note="Tata Nexon EV – top-up before a trip to Thrissur.")
    # Completed, paid and rated (older, for the earnings chart)
    _booking(edappally, meera, -20, "09:00", "11:00", 30, "completed", "paid",
             created_days_ago=22, payment_method="UPI",
             note="Hyundai Ioniq 5 – need a fast top-up before heading to Munnar.",
             rating=(5, "Fast 22 kW AC — added about 40% in under two hours. Friendly host and safe parking. Will book again."))
    _booking(edappally, arjun, -9, "10:00", "11:00", 15, "completed", "paid",
             created_days_ago=11, payment_method="Card",
             rating=(4, "Quick top-up and smooth handover. The parking bay is a bit tight for larger SUVs."))
    _booking(aluva, arjun, -15, "08:00", "10:00", 12, "completed", "paid",
             created_days_ago=17, payment_method="UPI",
             rating=(5, "Friendly host and very fair price. Would definitely stop here again."))
    # Approved + paid (upcoming)
    _booking(kalamassery, arjun, 2, "10:00", "11:00", 25, "approved", "paid",
             created_days_ago=1, payment_method="UPI",
             note="Tata Nexon EV – CCS2 port, arriving around 35% SOC.")
    _booking(marinedrive, meera, 3, "17:00", "19:00", 12, "approved", "paid",
             created_days_ago=1, payment_method="Card",
             note="MG ZS EV – evening top-up.")
    # Approved + unpaid (payment pending from the EV owner)
    _booking(edappally, meera, 1, "09:00", "11:00", 20, "approved", "unpaid",
             created_days_ago=1,
             note="Hyundai Ioniq 5 – morning top-up before work.")
    # Pending requests
    _booking(vyttila, arjun, 3, "16:00", "18:00", 15, "pending", "unpaid",
             created_days_ago=1,
             note="Tata Nexon EV, arriving with about 20% charge.")
    _booking(aluva, meera, 4, "07:00", "09:00", 10, "pending", "unpaid",
             created_days_ago=1,
             note="MG ZS EV – need a top-up before a trip to Thrissur.")
    # Rejected and cancelled history
    _booking(kakkanad, meera, 5, "13:00", "15:00", 10, "rejected", "unpaid",
             created_days_ago=2, note="Requested a longer slot than the host could confirm.")
    _booking(palarivattom, arjun, -3, "09:00", "11:00", 5, "cancelled", "refunded",
             created_days_ago=5, payment_method="UPI",
             note="Plans changed and I no longer needed the top-up.")

    db.session.flush()

    # ------------------------------------------------------------- complaints
    paid_booking = Booking.query.filter_by(status="approved", payment_status="paid").first()
    db.session.add_all(
        [
            Complaint(
                user=meera,
                subject="Booking request still pending with the host",
                message="My booking request at Vyttila Smart Charge has been waiting for approval since yesterday. Could the team nudge the host? I need to confirm my travel plans.",
                status="open",
                created_at=datetime.now() - timedelta(hours=20),
            ),
            Complaint(
                user=arjun,
                booking_id=paid_booking.id if paid_booking else None,
                subject="Payment marked paid, need slot confirmation",
                message="I completed the test payment for my Kalamassery booking but I am not sure whether the host has noted my arrival time. Please confirm my slot.",
                status="resolved",
                admin_response="We contacted the host and confirmed your slot for the scheduled time. Your payment remains valid for the booked slot. Thanks for flagging this!",
                created_at=datetime.now() - timedelta(days=3),
                resolved_at=datetime.now() - timedelta(days=2),
            ),
            Complaint(
                user=meera,
                subject="Invoice copy needed for reimbursement",
                message="Could you share a detailed invoice for my Fort Kochi charging session? I need it for office reimbursement.",
                status="in_review",
                created_at=datetime.now() - timedelta(days=1),
            ),
        ]
    )

    db.session.commit()
    return True
