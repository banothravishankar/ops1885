import random
from datetime import date, timedelta
from werkzeug.security import generate_password_hash


def init():
    from app import db, run_payroll, CLIENTS, STAGES
    from models import User, Vehicle, Rider, Delivery, Case, Fine

    db.create_all()
    if User.query.first():
        return
    random.seed(1885)
    t = date.today()
    db.session.add(
        User(email="admin@1885.demo", password_hash=generate_password_hash("admin1234"))
    )
    first = [
        "Ahmed",
        "Bilal",
        "Imran",
        "Sanjay",
        "Ravi",
        "Faisal",
        "Usman",
        "Tariq",
        "Naveen",
        "Hamza",
        "Ali",
        "Kamran",
        "Suresh",
        "Yusuf",
        "Zahid",
        "Rafiq",
        "Arif",
        "Nadeem",
        "Sameer",
        "Waqas",
    ]
    last = [
        "Khan",
        "Ali",
        "Hussain",
        "Singh",
        "Kumar",
        "Malik",
        "Sheikh",
        "Raza",
        "Das",
        "Ahmed",
    ]
    nat = ["Pakistan", "India", "Bangladesh", "Nepal", "Philippines"]
    vs = []
    for i in range(46):
        k = (
            "Bike"
            if i < 40
            else ["Dry Van", "Chiller Van", "Dry Canter", "MPV", "MPV", "Dry Van"][
                i - 40
            ]
        )
        vs.append(
            Vehicle(
                plate=f"DXB {random.choice('ABKMP')} {10000 + i * 37}",
                kind=k,
                model="Honda CB125" if k == "Bike" else "Mitsubishi",
                status="Active" if i % 11 else "Maintenance",
                mulkiya_expiry=t + timedelta(days=random.randint(-5, 300)),
            )
        )
    db.session.add_all(vs)
    db.session.flush()
    rs = []
    for i in range(40):
        st = "Onboarding" if i >= 36 else "Active"
        rs.append(
            Rider(
                code=f"R{i + 1:04d}",
                name=f"{random.choice(first)} {random.choice(last)}",
                nationality=random.choice(nat),
                phone=f"+97150{random.randint(1000000, 9999999)}",
                client=random.choices(CLIENTS, [4, 3, 2, 2, 2])[0],
                status=st,
                join_date=t - timedelta(days=random.randint(20, 700)),
                base_salary=random.choice([1000, 1200, 1500]),
                allowance=300,
                rate_per_order=random.choice([2.0, 2.5, 3.0]),
                vehicle_id=vs[i].id if st == "Active" else None,
                visa_expiry=t + timedelta(days=random.randint(-10, 500)),
                eid_expiry=t + timedelta(days=random.randint(-10, 500)),
                license_expiry=t + timedelta(days=random.randint(-10, 700)),
                insurance_expiry=t + timedelta(days=random.randint(-10, 300)),
            )
        )
    db.session.add_all(rs)
    db.session.flush()
    decliners = set(random.sample(range(36), 5))
    for i, r in enumerate(rs[:36]):
        base = random.gauss(25, 5)
        q = random.uniform(0.85, 0.98)
        for d in range(90):
            day = t - timedelta(days=89 - d)
            if random.random() < (0.35 if i in decliners and d > 70 else 0.12):
                continue
            o = max(
                3,
                int(
                    base
                    * (1.15 if day.weekday() in (4, 5) else 1)
                    * (1 - (0.4 * (d - 62) / 28 if i in decliners and d > 62 else 0))
                    + random.gauss(0, 3)
                ),
            )
            db.session.add(
                Delivery(
                    rider_id=r.id,
                    day=day,
                    orders=o,
                    on_time=int(o * min(1, max(0.6, q + random.gauss(0, 0.04)))),
                    km=round(o * random.uniform(3.5, 6), 1),
                    cod=round(o * random.uniform(8, 25), 2)
                    if r.client in ("Talabat", "Zomato")
                    else 0,
                )
            )
        for _ in range(random.randint(0, 3)):
            db.session.add(
                Fine(
                    rider_id=r.id,
                    day=t - timedelta(days=random.randint(0, 85)),
                    kind=random.choice(["Traffic", "Salik", "Damage"]),
                    amount=random.choice([50, 100, 200, 300]),
                )
            )
    for dept, stages in STAGES.items():
        for r in random.sample(rs, 12 if dept != "visa" else 8):
            stage = (
                random.choice(stages[:-1])
                if r.status == "Onboarding" or dept != "visa"
                else random.choice(stages)
            )
            db.session.add(
                Case(
                    rider_id=r.id,
                    dept=dept,
                    stage=stage,
                    due=t + timedelta(days=random.randint(-3, 30)),
                    cost=random.choice([350, 600, 1200, 3200]),
                    note="Demo case",
                )
            )
    db.session.commit()
    for m in sorted({(t - timedelta(days=30 * k)).strftime("%Y-%m") for k in range(3)}):
        run_payroll(m)
