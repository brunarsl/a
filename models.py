from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, date
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class Guest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(50))
    email = db.Column(db.String(120))
    document = db.Column(db.String(80))
    city = db.Column(db.String(80))

    reservations = db.relationship("Reservation", backref="guest", cascade="all, delete-orphan")

class Room(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(20), unique=True, nullable=False)
    room_type = db.Column(db.String(80), default="Standard")
    is_clean = db.Column(db.Boolean, default=True)

    reservations = db.relationship("Reservation", backref="room")

class Reservation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    guest_id = db.Column(db.Integer, db.ForeignKey("guest.id"), nullable=False)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=False)
    check_in = db.Column(db.Date, nullable=False)
    check_out = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(30), default="Reservado")  # Reservado, Check-in, Check-out, Cancelado
    price_total = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text)

class Tariff(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_type = db.Column(db.String(80), nullable=False)
    price = db.Column(db.Float, nullable=False)
    notes = db.Column(db.String(200))

class Finance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.Date, default=date.today)
    description = db.Column(db.String(200))
    income = db.Column(db.Float, default=0.0)
    expense = db.Column(db.Float, default=0.0)

class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    is_admin = db.Column(db.Boolean, default=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
