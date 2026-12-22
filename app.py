import os, io, csv
from datetime import date, timedelta
from collections import defaultdict
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    send_file,
    Response,
    abort,
)
from flask_login import LoginManager, login_user, logout_user, login_required
from sqlalchemy import func
from werkzeug.security import check_password_hash
from models import db, User, Vehicle, Rider, Delivery, Case, Fine, Payroll
import ai

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me")
url = os.environ.get("DATABASE_URL", "sqlite:///ops1885.db")
app.config["SQLALCHEMY_DATABASE_URI"] = url.replace("postgres://", "postgresql://", 1)
db.init_app(app)
login = LoginManager(app)
login.login_view = "login_page"

# ---- Business rules: ASSUMED demo values. Edit to match real contracts. ----
REV_PER_ORDER = {
    "Talabat": 6.5,
    "Zomato": 6.0,
    "Careem": 7.0,
    "Noon": 6.8,
    "Amazon": 7.5,
}
BONUS = [(900, 600), (700, 350), (500, 150)]  # (monthly orders >=, bonus AED)
ONTIME_BONUS = (400, 95, 100)  # min orders, min on-time %, bonus AED
CLIENTS = list(REV_PER_ORDER)
STAGES = {
    "visa": [
        "Offer letter",
        "Entry permit",
        "Status change",
        "Medical test",
        "Emirates ID",
        "Visa stamping",
        "Completed",
    ],
    "insurance": ["Quote", "Policy issued", "Card delivered", "Completed"],
    "c3card": [
        "Documents",
        "RTA test booked",
        "Test passed",
        "Card issued",
        "Completed",
    ],
    "driving_school": [
        "Enrolled",
        "Theory",
        "Road test booked",
        "License issued",
        "Completed",
    ],
}
TITLES = {
    "visa": "Visa",
    "insurance": "Insurance",
    "c3card": "C3 Card",
    "driving_school": "Driving School",
}


@login.user_loader
def load_user(i):
    return db.session.get(User, int(i))


@app.template_filter("aed")
def aed(v):
    return f"AED {v or 0:,.0f}"


@app.context_processor
def nav():
    return dict(TITLES=TITLES, today=date.today())


def month_bounds(m):
    y, mo = map(int, m.split("-"))
    return date(y, mo, 1), date(y + (mo == 12), mo % 12 + 1, 1)


def run_payroll(m):
    s, e = month_bounds(m)
    Payroll.query.filter_by(month=m).delete()
    for r in Rider.query.filter(Rider.status != "Resigned"):
        ds = Delivery.query.filter(
            Delivery.rider_id == r.id, Delivery.day >= s, Delivery.day < e
        ).all()
        if not ds:
            continue
        o = sum(d.orders for d in ds)
        ot = sum(d.on_time for d in ds)
        pct = ot / o * 100 if o else 0
        bonus = next((b for t, b in BONUS if o >= t), 0)
        if o >= ONTIME_BONUS[0] and pct >= ONTIME_BONUS[1]:
            bonus += ONTIME_BONUS[2]
        ded = sum(
            f.amount
            for f in Fine.query.filter(
                Fine.rider_id == r.id, Fine.day >= s, Fine.day < e
            )
        )
        pay = o * r.rate_per_order
        db.session.add(
            Payroll(
                rider_id=r.id,
                month=m,
                orders=o,
                on_time_pct=round(pct, 1),
                base=r.base_salary,
                allowance=r.allowance,
                order_pay=pay,
                bonus=bonus,
                deductions=ded,
                net=r.base_salary + r.allowance + pay + bonus - ded,
            )
        )
    db.session.commit()


def expiring_docs(days=60):
    lim = date.today() + timedelta(days=days)
    out = []
    for r in Rider.query.filter(Rider.status != "Resigned"):
        for label, d in [
            ("Visa", r.visa_expiry),
            ("Emirates ID", r.eid_expiry),
            ("Licence", r.license_expiry),
            ("Insurance", r.insurance_expiry),
        ]:
            if d and d <= lim:
                out.append((r.name, label, d, (d - date.today()).days, r.id))
    for v in Vehicle.query.filter(
        Vehicle.mulkiya_expiry != None, Vehicle.mulkiya_expiry <= lim
    ):
        out.append(
            (
                v.plate,
                "Mulkiya",
                v.mulkiya_expiry,
                (v.mulkiya_expiry - date.today()).days,
                None,
            )
        )
    return sorted(out, key=lambda x: x[3])


def monthly_finance():
    rev, rows = (
        defaultdict(float),
        Delivery.query.join(Rider)
        .with_entities(Delivery.day, Delivery.orders, Rider.client)
        .all(),
    )
    for d, o, c in rows:
        rev[d.strftime("%Y-%m")] += o * REV_PER_ORDER.get(c, 6.5)
    cost = dict(
        db.session.query(Payroll.month, func.sum(Payroll.net))
        .group_by(Payroll.month)
        .all()
    )
    months = sorted(cost)
    return months, [round(rev[m]) for m in months], [round(cost[m]) for m in months]


def analysis(days=28):
    since = date.today() - timedelta(days=days - 1)
    rows = defaultdict(list)
    for d in Delivery.query.filter(Delivery.day >= since).order_by(Delivery.day):
        rows[d.rider_id].append((d.day, d.orders, d.on_time))
    active = {r.id: r for r in Rider.query.filter_by(status="Active")}
    rows = {k: v for k, v in rows.items() if k in active}
    fines = dict(
        db.session.query(Fine.rider_id, func.count(Fine.id))
        .filter(Fine.day >= since)
        .group_by(Fine.rider_id)
        .all()
    )
    exp = {}
    for n, l, d, left, rid in expiring_docs():
        if rid:
            exp[rid] = 1
    res = ai.analyze(rows, fines, exp)
    for x in res:
        x["name"] = active[x["rid"]].name
        x["client"] = active[x["rid"]].client
    return res


# ---------------- auth ----------------
@app.route("/login", methods=["GET", "POST"])
def login_page():
    if request.method == "POST":
        u = User.query.filter_by(email=request.form["email"].strip().lower()).first()
        if u and check_password_hash(u.password_hash, request.form["password"]):
            login_user(u)
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    logout_user()
    return redirect(url_for("login_page"))


# ---------------- dashboard ----------------
@app.route("/")
@login_required
def dashboard():
    t = date.today()
    s30 = t - timedelta(days=29)
    daily = dict(
        db.session.query(Delivery.day, func.sum(Delivery.orders))
        .filter(Delivery.day >= s30)
        .group_by(Delivery.day)
        .all()
    )
    labels = [(s30 + timedelta(i)) for i in range(30)]
    series = [int(daily.get(d, 0)) for d in labels]
    fc = ai.forecast(series)
    byc = (
        db.session.query(
            Rider.client, func.sum(Delivery.orders), func.sum(Delivery.on_time)
        )
        .join(Rider)
        .filter(Delivery.day >= s30)
        .group_by(Rider.client)
        .all()
    )
    top = (
        db.session.query(Rider.name, func.sum(Delivery.orders))
        .join(Rider)
        .filter(Delivery.day >= s30)
        .group_by(Rider.name)
        .order_by(func.sum(Delivery.orders).desc())
        .limit(10)
        .all()
    )
    months, rev, cost = monthly_finance()
    tot = sum(series)
    ot = sum(x[2] or 0 for x in byc)
    data = dict(
        labels=[d.strftime("%d %b") for d in labels]
        + [(t + timedelta(i + 1)).strftime("%d %b") for i in range(14)],
        actual=series + [None] * 14,
        forecast=[None] * 29 + [series[-1]] + fc,
        clients=[c for c, _, _ in byc],
        c_orders=[int(o) for _, o, _ in byc],
        c_ontime=[round((ot_ or 0) / o * 100, 1) for _, o, ot_ in byc],
        top=[n for n, _ in top],
        top_o=[int(o) for _, o in top],
        months=months,
        rev=rev,
        cost=cost,
    )
    kpi = dict(
        riders=Rider.query.filter_by(status="Active").count(),
        onboard=Rider.query.filter_by(status="Onboarding").count(),
        orders=tot,
        ontime=round(ot / tot * 100, 1) if tot else 0,
        today=series[-1],
        fleet=Vehicle.query.filter_by(status="Active").count(),
        cases=Case.query.filter(Case.stage != "Completed").count(),
        alerts=len(expiring_docs()),
    )
    return render_template("dashboard.html", k=kpi, data=data)


# ---------------- operations / riders / vehicles ----------------
@app.route("/operations", methods=["GET", "POST"])
@login_required
def operations():
    if request.method == "POST":
        f = request.form
        db.session.add(
            Delivery(
                rider_id=int(f["rider_id"]),
                day=date.fromisoformat(f["day"]),
                orders=int(f["orders"]),
                on_time=min(int(f["on_time"]), int(f["orders"])),
                km=float(f["km"] or 0),
                cod=float(f["cod"] or 0),
            )
        )
        db.session.commit()
        flash("Delivery entry saved.")
        return redirect(url_for("operations"))
    t = date.today()
    recent = (
        Delivery.query.order_by(Delivery.day.desc(), Delivery.id.desc()).limit(15).all()
    )
    fleet = (
        db.session.query(Vehicle.kind, Vehicle.status, func.count())
        .group_by(Vehicle.kind, Vehicle.status)
        .all()
    )
    today = (
        db.session.query(func.sum(Delivery.orders), func.sum(Delivery.cod))
        .filter(Delivery.day == t)
        .first()
    )
    return render_template(
        "operations.html",
        riders=Rider.query.filter_by(status="Active").order_by(Rider.name).all(),
        recent=recent,
        fleet=fleet,
        today_orders=today[0] or 0,
        today_cod=today[1] or 0,
    )


@app.route("/riders", methods=["GET", "POST"])
@login_required
def riders():
    if request.method == "POST":
        f = request.form
        n = Rider.query.count() + 1
        db.session.add(
            Rider(
                code=f"R{n:04d}",
                name=f["name"],
                nationality=f["nationality"],
                phone=f["phone"],
                client=f["client"],
                status="Onboarding",
                join_date=date.today(),
                base_salary=float(f["base"]),
                rate_per_order=float(f["rate"]),
            )
        )
        db.session.commit()
        flash(
            "Rider added with status Onboarding. Open a visa case to start the process."
        )
        return redirect(url_for("riders"))
    return render_template(
        "riders.html",
        items=Rider.query.order_by(Rider.status, Rider.name).all(),
        clients=CLIENTS,
    )


@app.route("/riders/<int:rid>")
@login_required
def rider(rid):
    r = db.get_or_404(Rider, rid)
    s = date.today() - timedelta(days=29)
    ds = {
        d.day: d
        for d in Delivery.query.filter(Delivery.rider_id == rid, Delivery.day >= s)
    }
    days = [s + timedelta(i) for i in range(30)]
    return render_template(
        "rider.html",
        r=r,
        labels=[d.strftime("%d %b") for d in days],
        orders=[ds[d].orders if d in ds else 0 for d in days],
        pays=Payroll.query.filter_by(rider_id=rid).order_by(Payroll.month.desc()).all(),
        cases=Case.query.filter_by(rider_id=rid).all(),
        stages=STAGES,
    )


@app.route("/vehicles", methods=["GET", "POST"])
@login_required
def vehicles():
    if request.method == "POST":
        f = request.form
        db.session.add(
            Vehicle(
                plate=f["plate"],
                kind=f["kind"],
                model=f["model"],
                status="Onboarding",
                mulkiya_expiry=date.fromisoformat(f["mulkiya"])
                if f["mulkiya"]
                else None,
            )
        )
        db.session.commit()
        flash("Vehicle added as Onboarding.")
        return redirect(url_for("vehicles"))
    return render_template(
        "vehicles.html", items=Vehicle.query.order_by(Vehicle.kind, Vehicle.plate).all()
    )


@app.route("/vehicles/<int:vid>/status", methods=["POST"])
@login_required
def vehicle_status(vid):
    db.get_or_404(Vehicle, vid).status = request.form["status"]
    db.session.commit()
    return redirect(url_for("vehicles"))


# ---------------- departments ----------------
@app.route("/dept/<dept>", methods=["GET", "POST"])
@login_required
def dept(dept):
    if dept not in STAGES:
        abort(404)
    if request.method == "POST":
        f = request.form
        db.session.add(
            Case(
                rider_id=int(f["rider_id"]),
                dept=dept,
                stage=STAGES[dept][0],
                due=date.fromisoformat(f["due"]) if f["due"] else None,
                cost=float(f["cost"] or 0),
                note=f["note"],
            )
        )
        db.session.commit()
        flash("Case opened.")
        return redirect(url_for("dept", dept=dept))
    return render_template(
        "dept.html",
        dept=dept,
        stages=STAGES[dept],
        items=Case.query.filter_by(dept=dept).order_by(Case.id.desc()).all(),
        riders=Rider.query.filter(Rider.status != "Resigned")
        .order_by(Rider.name)
        .all(),
    )


@app.route("/case/<int:cid>/next", methods=["POST"])
@login_required
def case_next(cid):
    c = db.get_or_404(Case, cid)
    st = STAGES[c.dept]
    i = st.index(c.stage)
    if i < len(st) - 1:
        c.stage = st[i + 1]
    if c.dept == "visa" and c.stage == "Completed" and c.rider.status == "Onboarding":
        c.rider.status = "Active"
        flash(f"{c.rider.name} is now Active.")
    db.session.commit()
    return redirect(url_for("dept", dept=c.dept))


# ---------------- payroll ----------------
@app.route("/payroll", methods=["GET", "POST"])
@login_required
def payroll():
    m = request.values.get("month") or date.today().strftime("%Y-%m")
    if request.method == "POST":
        run_payroll(m)
        flash(f"Payroll for {m} calculated.")
    rows = Payroll.query.filter_by(month=m).join(Rider).order_by(Rider.name).all()
    return render_template(
        "payroll.html",
        m=m,
        rows=rows,
        total=sum(r.net for r in rows),
        bonus=sum(r.bonus for r in rows),
        bonus_rules=BONUS,
        ob=ONTIME_BONUS,
    )


@app.route("/payslip/<int:pid>.pdf")
@login_required
def payslip(pid):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    p = db.get_or_404(Payroll, pid)
    r = p.rider
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, h - 60, "1885 Delivery Services")
    c.setFont("Helvetica", 11)
    c.drawString(50, h - 80, f"Payslip for {p.month}")
    y = h - 120
    for k, v in [
        ("Rider", f"{r.name} ({r.code})"),
        ("Client", r.client),
        ("Orders delivered", p.orders),
        ("On-time rate", f"{p.on_time_pct}%"),
    ]:
        c.drawString(50, y, f"{k}:")
        c.drawString(200, y, str(v))
        y -= 18
    y -= 10
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y, "Earnings")
    c.drawString(400, y, "AED")
    y -= 20
    c.setFont("Helvetica", 11)
    for k, v in [
        ("Basic salary", p.base),
        ("Allowance", p.allowance),
        (f"Order pay ({p.orders} x {r.rate_per_order})", p.order_pay),
        ("Performance bonus", p.bonus),
    ]:
        c.drawString(50, y, k)
        c.drawRightString(460, y, f"{v:,.2f}")
        y -= 18
    c.setFont("Helvetica-Bold", 11)
    y -= 6
    c.drawString(50, y, "Deductions (fines)")
    c.drawRightString(460, y, f"-{p.deductions:,.2f}")
    y -= 28
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, y, "Net pay")
    c.drawRightString(460, y, f"{p.net:,.2f}")
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 60, "System-generated payslip. Demo data.")
    c.save()
    buf.seek(0)
    return send_file(
        buf, mimetype="application/pdf", download_name=f"payslip_{r.code}_{p.month}.pdf"
    )


# ---------------- reports / AI / downloads ----------------
@app.route("/reports")
@login_required
def reports():
    m = request.args.get("month") or date.today().strftime("%Y-%m")
    s, e = month_bounds(m)
    rows = (
        db.session.query(
            Rider.client,
            func.sum(Delivery.orders),
            func.sum(Delivery.on_time),
            func.sum(Delivery.cod),
            func.sum(Delivery.km),
        )
        .join(Rider)
        .filter(Delivery.day >= s, Delivery.day < e)
        .group_by(Rider.client)
        .all()
    )
    client = [
        (
            c,
            int(o),
            round((t or 0) / o * 100, 1),
            o * REV_PER_ORDER.get(c, 6.5),
            cod or 0,
            km or 0,
        )
        for c, o, t, cod, km in rows
    ]
    fines = (
        db.session.query(Fine.kind, func.count(), func.sum(Fine.amount))
        .filter(Fine.day >= s, Fine.day < e)
        .group_by(Fine.kind)
        .all()
    )
    return render_template(
        "reports.html",
        m=m,
        client=client,
        fines=fines,
        alerts=expiring_docs(),
        tables=sorted(TABLES),
    )


TABLES = {
    "riders": Rider,
    "vehicles": Vehicle,
    "deliveries": Delivery,
    "cases": Case,
    "fines": Fine,
    "payroll": Payroll,
}


@app.route("/export/<name>.csv")
@login_required
def export(name):
    M = TABLES.get(name) or abort(404)
    cols = [c.name for c in M.__table__.columns]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(cols)
    for row in M.query.all():
        w.writerow([getattr(row, c) for c in cols])
    return Response(
        out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={name}.csv"},
    )


@app.route("/download/db")
@login_required
def download_db():
    if db.engine.url.get_backend_name() != "sqlite":
        flash("Use CSV export or pg_dump for PostgreSQL.")
        return redirect(url_for("reports"))
    return send_file(
        db.engine.url.database, as_attachment=True, download_name="ops1885.db"
    )


@app.route("/ai", methods=["GET", "POST"])
@login_required
def ai_page():
    res = analysis()
    since = date.today() - timedelta(days=27)
    daily = [
        int(v or 0)
        for _, v in db.session.query(Delivery.day, func.sum(Delivery.orders))
        .filter(Delivery.day >= since)
        .group_by(Delivery.day)
        .order_by(Delivery.day)
        .all()
    ]
    fc = ai.forecast(daily)
    last14 = sum(daily[-14:])
    stats = dict(
        orders=sum(daily),
        ontime=round(sum(x["ontime"] for x in res) / max(len(res), 1), 1),
        forecast_total=sum(fc),
        forecast_dir="up" if sum(fc) >= last14 else "down",
        high=sum(1 for x in res if x["level"] == "High"),
        top_risk=[x["name"] for x in res[:3] if x["risk"] >= 25],
        top_perf=[x["name"] for x in sorted(res, key=lambda x: -x["score"])[:3]],
        expiring=len(expiring_docs()),
    )
    text, src = ai.summary_text(stats) if request.method == "POST" else (None, None)
    return render_template(
        "ai.html",
        res=res,
        stats=stats,
        text=text,
        src=src,
        has_key=bool(os.environ.get("ANTHROPIC_API_KEY")),
    )


if __name__ == "__main__":
    from seed import init

    with app.app_context():
        init()
    app.run(debug=True)
else:
    from seed import init

    with app.app_context():
        init()
