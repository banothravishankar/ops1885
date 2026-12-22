# 1885 Delivery Services: management console (Flask + SQLite/PostgreSQL)
Run: `pip install -r requirements.txt` then `python app.py` -> http://127.0.0.1:5000
Login: admin@1885.demo / admin1234 (demo data is seeded on first run; delete ops1885.db to reset)
Modules: dashboard + charts, operations, riders, vehicles, Visa / Insurance / C3 Card / Driving School pipelines, payroll + PDF payslips,
reports, CSV and database download, AI insights.
Business rules (client rates, bonus tiers) are ASSUMED demo values at the top of app.py. Replace with real contract numbers.
AI: forecast and risk scoring run offline. Set ANTHROPIC_API_KEY for Claude-written summaries.
Deploy: gunicorn app:app, set SECRET_KEY and DATABASE_URL (PostgreSQL) on Render/Railway.
