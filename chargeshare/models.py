"""Database models for ChargeShare."""
from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db

ROLES = ("ev_owner", "homeowner", "admin")
ROLE_LABELS = {
    "ev_owner": "EV Owner",
    "homeowner": "Homeowner / Charger Owner",
    "admin": "Administrator",
}

BOOKING_STATUSES = ("pending", "approved", "rejected", "completed", "cancelled")
PAYMENT_STATUSES = ("unpaid", "paid", "refunded")
COMPLAINT_STATUSES = ("open", "in_review", "resolved")
CONNECTOR_TYPES = ("Type 2 AC", "CCS2 DC", "CHAdeMO DC", "15A Wall Socket")
PAYMENT_METHODS = ("UPI", "Card", "Netbanking")

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
ALL_DAYS = "0,1,2,3,4,5,6"


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    phone = db.Column(db.String(20))
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="ev_owner")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    chargers = db.relationship(
        "Charger", back_populates="owner", lazy="selectin", cascade="all, delete-orphan"
    )
    bookings = db.relationship(
        "Booking",
        back_populates="ev_owner",
        lazy="dynamic",
        foreign_keys="Booking.ev_owner_id",
    )
    complaints = db.relationship(
        "Complaint", back_populates="user", lazy="selectin", cascade="all, delete-orphan"
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def role_label(self):
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def initials(self):
        parts = [p for p in (self.name or "").split() if p]
        return "".join(p[0].upper() for p in parts[:2]) or "U"

    @property
    def is_ev_owner(self):
        return self.role == "ev_owner"

    @property
    def is_homeowner(self):
        return self.role == "homeowner"

    @property
    def is_admin(self):
        return self.role == "admin"

    def __repr__(self):
        return f"<User {self.email} ({self.role})>"


class Charger(db.Model):
    __tablename__ = "chargers"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    address = db.Column(db.String(200), nullable=False)
    city = db.Column(db.String(80), nullable=False)
    state = db.Column(db.String(80))
    pincode = db.Column(db.String(10))
    lat = db.Column(db.Float, nullable=False)
    lng = db.Column(db.Float, nullable=False)
    connector_type = db.Column(db.String(40), nullable=False, default="Type 2 AC")
    power_kw = db.Column(db.Float, nullable=False, default=7.4)
    price_per_kwh = db.Column(db.Float, nullable=False, default=12.0)
    available_from = db.Column(db.Time, nullable=False, default=lambda: datetime.strptime("06:00", "%H:%M").time())
    available_to = db.Column(db.Time, nullable=False, default=lambda: datetime.strptime("22:00", "%H:%M").time())
    available_days = db.Column(db.String(20), nullable=False, default=ALL_DAYS)
    instructions = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    owner = db.relationship("User", back_populates="chargers")
    bookings = db.relationship("Booking", back_populates="charger", lazy="dynamic")
    ratings = db.relationship(
        "Rating", back_populates="charger", lazy="selectin", cascade="all, delete-orphan"
    )

    @property
    def avg_rating(self):
        if not self.ratings:
            return 0.0
        return round(sum(r.stars for r in self.ratings) / len(self.ratings), 1)

    @property
    def rating_count(self):
        return len(self.ratings)

    @property
    def day_list(self):
        days = []
        for part in (self.available_days or "").split(","):
            part = part.strip()
            if part.isdigit() and 0 <= int(part) <= 6:
                days.append(int(part))
        return sorted(set(days))

    @property
    def days_label(self):
        days = self.day_list
        if days == list(range(7)):
            return "Every day"
        if days == [0, 1, 2, 3, 4]:
            return "Weekdays (Mon–Fri)"
        if days == [5, 6]:
            return "Weekends (Sat–Sun)"
        return ", ".join(DAY_NAMES[d] for d in days) or "No days selected"

    @property
    def schedule_label(self):
        return f"{self.available_from.strftime('%I:%M %p').lstrip('0')} – {self.available_to.strftime('%I:%M %p').lstrip('0')}"

    @property
    def lat_lng(self):
        return f"{self.lat:.6f},{self.lng:.6f}"

    def __repr__(self):
        return f"<Charger {self.title}>"


class Booking(db.Model):
    __tablename__ = "bookings"

    id = db.Column(db.Integer, primary_key=True)
    charger_id = db.Column(
        db.Integer, db.ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ev_owner_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    booking_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    energy_kwh = db.Column(db.Float, nullable=False)
    estimated_cost = db.Column(db.Float, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    payment_status = db.Column(db.String(20), nullable=False, default="unpaid")
    payment_method = db.Column(db.String(20))
    payment_ref = db.Column(db.String(40))
    paid_at = db.Column(db.DateTime)
    note = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)

    charger = db.relationship("Charger", back_populates="bookings")
    ev_owner = db.relationship(
        "User", back_populates="bookings", foreign_keys=[ev_owner_id]
    )
    rating = db.relationship(
        "Rating", back_populates="booking", uselist=False, cascade="all, delete-orphan"
    )

    @property
    def duration_minutes(self):
        return (self.end_time.hour * 60 + self.end_time.minute) - (
            self.start_time.hour * 60 + self.start_time.minute
        )

    @property
    def duration_hours(self):
        return round(max(self.duration_minutes, 0) / 60.0, 2)

    @property
    def duration_label(self):
        mins = max(self.duration_minutes, 0)
        h, m = divmod(mins, 60)
        if h and m:
            return f"{h}h {m}m"
        if h:
            return f"{h} hour{'s' if h > 1 else ''}"
        return f"{m} min"

    @property
    def max_energy_kwh(self):
        return round(self.duration_hours * self.charger.power_kw, 1)

    @property
    def time_label(self):
        fmt = lambda t: t.strftime("%I:%M %p").lstrip("0")
        return f"{fmt(self.start_time)} – {fmt(self.end_time)}"

    def __repr__(self):
        return f"<Booking #{self.id} {self.status}>"


class Rating(db.Model):
    __tablename__ = "ratings"

    id = db.Column(db.Integer, primary_key=True)
    booking_id = db.Column(
        db.Integer, db.ForeignKey("bookings.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    charger_id = db.Column(
        db.Integer, db.ForeignKey("chargers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ev_owner_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    stars = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    booking = db.relationship("Booking", back_populates="rating")
    charger = db.relationship("Charger", back_populates="ratings")
    ev_owner = db.relationship("User")

    def __repr__(self):
        return f"<Rating {self.stars}★ booking={self.booking_id}>"


class Complaint(db.Model):
    __tablename__ = "complaints"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    booking_id = db.Column(db.Integer, db.ForeignKey("bookings.id", ondelete="SET NULL"))
    subject = db.Column(db.String(140), nullable=False)
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    admin_response = db.Column(db.Text)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    resolved_at = db.Column(db.DateTime)

    user = db.relationship("User", back_populates="complaints")
    booking = db.relationship("Booking")

    def __repr__(self):
        return f"<Complaint #{self.id} {self.status}>"
