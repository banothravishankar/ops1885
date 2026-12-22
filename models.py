from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)


class Vehicle(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    plate = db.Column(db.String(20), unique=True, nullable=False)
    kind = db.Column(
        db.String(30), nullable=False
    )  # Bike, Dry Van, Chiller Van, Canter, MPV
    model = db.Column(db.String(60))
    status = db.Column(
        db.String(20), default="Onboarding"
    )  # Onboarding/Active/Maintenance
    mulkiya_expiry = db.Column(db.Date)


class Rider(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(12), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    nationality = db.Column(db.String(40))
    phone = db.Column(db.String(30))
    client = db.Column(db.String(30), default="Talabat")
    status = db.Column(
        db.String(20), default="Onboarding"
    )  # Onboarding/Active/Resigned
    join_date = db.Column(db.Date)
    base_salary = db.Column(db.Float, default=1200)
    allowance = db.Column(db.Float, default=300)
    rate_per_order = db.Column(db.Float, default=2.5)
    vehicle_id = db.Column(db.Integer, db.ForeignKey("vehicle.id"))
    vehicle = db.relationship("Vehicle")
    visa_expiry = db.Column(db.Date)
    eid_expiry = db.Column(db.Date)
    license_expiry = db.Column(db.Date)
    insurance_expiry = db.Column(db.Date)


class Delivery(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("rider.id"), index=True)
    rider = db.relationship("Rider")
    day = db.Column(db.Date, index=True)
    orders = db.Column(db.Integer, default=0)
    on_time = db.Column(db.Integer, default=0)
    km = db.Column(db.Float, default=0)
    cod = db.Column(db.Float, default=0)  # cash on delivery collected (AED)


class Case(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("rider.id"))
    rider = db.relationship("Rider")
    dept = db.Column(db.String(20), index=True)
    stage = db.Column(db.String(30))
    due = db.Column(db.Date)
    cost = db.Column(db.Float, default=0)
    note = db.Column(db.String(200))


class Fine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("rider.id"))
    rider = db.relationship("Rider")
    day = db.Column(db.Date)
    kind = db.Column(db.String(40))  # Traffic, Salik, Damage, Advance
    amount = db.Column(db.Float)


class Payroll(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey("rider.id"), index=True)
    rider = db.relationship("Rider")
    month = db.Column(db.String(7), index=True)
    orders = db.Column(db.Integer)
    on_time_pct = db.Column(db.Float)
    base = db.Column(db.Float)
    allowance = db.Column(db.Float)
    order_pay = db.Column(db.Float)
    bonus = db.Column(db.Float)
    deductions = db.Column(db.Float)
    net = db.Column(db.Float)
