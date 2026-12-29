
import os
import sqlite3
import secrets
import smtplib
import tempfile
import time
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps

import requests
from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, flash
from werkzeug.security import generate_password_hash, check_password_hash

from trading.tickerall_client import connect_session, get_client, symbols as broker_symbols
from trading.signals import scan_symbols
from trading.gemini_scanner import scan_image
from trading.bot import bot_runner

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", secrets.token_hex(32))
DB = os.getenv("DATABASE_PATH", "profit_reaper.db")
DISCLAIMER = "Trading carries a high risk of loss. Signals and bot output are not financial advice. No profits are guaranteed."

PLANS = {
    "weekly": {"name": "Weekly", "price": 5, "days": 7},
    "monthly": {"name": "Monthly", "price": 10, "days": 30},
    "unlimited": {"name": "Unlimited", "price": 15, "days": 36500},
}


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS licenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT UNIQUE NOT NULL,
            email TEXT NOT NULL,
            plan TEXT NOT NULL,
            expires_at TEXT,
            used INTEGER DEFAULT 0,
            activated_at TEXT,
            device TEXT
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL,
            plan TEXT NOT NULL,
            amount REAL NOT NULL,
            reference TEXT NOT NULL,
            status TEXT DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS security_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT,
            ip TEXT,
            event TEXT,
            details TEXT,
            created_at TEXT NOT NULL
        );
        """)
        admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.getenv("ADMIN_PASSWORD", "").strip()
        if admin_email and admin_password:
            row = conn.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone()
            if not row:
                conn.execute(
                    "INSERT INTO users(email,password_hash,is_admin,created_at) VALUES(?,?,?,?)",
                    (admin_email, generate_password_hash(admin_password), 1, datetime.now(timezone.utc).isoformat()),
                )


def log_event(email, event, details=""):
    with db() as conn:
        conn.execute(
            "INSERT INTO security_logs(email,ip,event,details,created_at) VALUES(?,?,?,?,?)",
            (email, request.remote_addr, event, details, datetime.now(timezone.utc).isoformat()),
        )


def current_user():
    if "user_id" not in session:
        return None
    with db() as conn:
        return conn.execute("SELECT * FROM users WHERE id=?", (session["user_id"],)).fetchone()


def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper


def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or not u["is_admin"]:
            flash("Admin access required.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapper


def has_access(user):
    if not user:
        return False
    if user["is_admin"]:
        return True
    email = user["email"]
    with db() as conn:
        lic = conn.execute(
            "SELECT * FROM licenses WHERE email=? AND used=1 AND (expires_at IS NULL OR expires_at > ?) ORDER BY id DESC LIMIT 1",
            (email, datetime.now(timezone.utc).isoformat()),
        ).fetchone()
        return lic is not None


def send_key_email(to_email, key, plan):
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        return False
    msg = EmailMessage()
    msg["Subject"] = "Your Profit Reaper Robot activation key"
    msg["From"] = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", ""))
    msg["To"] = to_email
    msg.set_content(
        f"Your Profit Reaper Robot {plan} activation key is:\n\n{key}\n\n"
        "Activate it in the app. The key can be used once.\n\n"
        f"{DISCLAIMER}"
    )
    try:
        with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587")), timeout=20) as s:
            s.starttls()
            user = os.getenv("SMTP_USER", "")
            pwd = os.getenv("SMTP_PASSWORD", "")
            if user:
                s.login(user, pwd)
            s.send_message(msg)
        return True
    except Exception:
        return False


@app.context_processor
def inject_globals():
    return {"disclaimer": DISCLAIMER, "plans": PLANS, "user": current_user()}


@app.route("/")
def index():
    return render_template("index.html", ecocash=os.getenv("ECOCASH_NUMBER", "0786351730"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect(url_for("register"))
        try:
            with db() as conn:
                conn.execute(
                    "INSERT INTO users(email,password_hash,is_admin,created_at) VALUES(?,?,0,?)",
                    (email, generate_password_hash(password), datetime.now(timezone.utc).isoformat()),
                )
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("That email is already registered.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with db() as conn:
            user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            log_event(email, "login_success")
            return redirect(url_for("dashboard"))
        log_event(email, "login_failed", "Invalid credentials")
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html", access=has_access(current_user()))


@app.route("/scanner")
@login_required
def scanner():
    return render_template("scanner.html", access=has_access(current_user()))


@app.route("/news")
@login_required
def news():
    return render_template("news.html")


@app.route("/admin")
@login_required
@admin_required
def admin():
    with db() as conn:
        payments = conn.execute("SELECT * FROM payments ORDER BY id DESC LIMIT 50").fetchall()
        licenses = conn.execute("SELECT * FROM licenses ORDER BY id DESC LIMIT 50").fetchall()
        logs = conn.execute("SELECT * FROM security_logs ORDER BY id DESC LIMIT 50").fetchall()
    return render_template("admin.html", payments=payments, licenses=licenses, logs=logs)


@app.route("/pay", methods=["POST"])
@login_required
def pay():
    plan = request.form.get("plan")
    if plan not in PLANS:
        flash("Invalid plan.", "error")
        return redirect(url_for("index"))
    reference = "PRR-" + secrets.token_hex(4).upper()
    with db() as conn:
        conn.execute(
            "INSERT INTO payments(email,plan,amount,reference,status,created_at) VALUES(?,?,?,?,?,?)",
            (current_user()["email"], plan, PLANS[plan]["price"], reference, "pending", datetime.now(timezone.utc).isoformat()),
        )
    flash(f"Payment reference {reference}. Pay {PLANS[plan]['price']} USD to EcoCash {os.getenv('ECOCASH_NUMBER','0786351730')}, then wait for admin approval.", "success")
    return redirect(url_for("dashboard"))


@app.route("/activate", methods=["POST"])
@login_required
def activate():
    key = request.form.get("key", "").strip().upper()
    device = request.form.get("device", "browser")[:120]
    with db() as conn:
        lic = conn.execute("SELECT * FROM licenses WHERE key=?", (key,)).fetchone()
        if not lic:
            log_event(current_user()["email"], "activation_failed", "Unknown key")
            flash("Invalid activation key.", "error")
            return redirect(url_for("dashboard"))
        if lic["used"]:
            log_event(current_user()["email"], "activation_failed", "Key already used")
            flash("This key has already been used. Each key works once.", "error")
            return redirect(url_for("dashboard"))
        conn.execute(
            "UPDATE licenses SET used=1, activated_at=?, device=? WHERE id=?",
            (datetime.now(timezone.utc).isoformat(), device, lic["id"]),
        )
    flash("License activated.", "success")
    return redirect(url_for("dashboard"))


@app.route("/api/connect", methods=["POST"])
@login_required
def api_connect():
    data = request.get_json(force=True)
    try:
        client, sess = connect_session(
            server=data["server"].strip(),
            account=int(data["account"]),
            password=data["password"],
            broker=data.get("broker", "mt5"),
        )
        account_id = getattr(sess, "account_id", None) or getattr(sess, "accountId", None)
        if not account_id:
            raise RuntimeError("TickerAll did not return an account id")
        session["tickerall_account_id"] = str(account_id)
        session["tickerall_server"] = data["server"].strip()
        log_event(current_user()["email"], "broker_connected", data["server"])
        return jsonify({"ok": True, "account_id": str(account_id), "demo": bool(getattr(sess, "is_demo", False))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/symbols")
@login_required
def api_symbols():
    account_id = session.get("tickerall_account_id")
    if not account_id:
        return jsonify({"ok": False, "error": "Connect a broker account first"}), 400
    try:
        syms = broker_symbols(account_id)
        clean = []
        for s in syms:
            if isinstance(s, str):
                clean.append(s)
            elif isinstance(s, dict):
                clean.append(s.get("name") or s.get("symbol"))
            else:
                clean.append(getattr(s, "name", None) or getattr(s, "symbol", None))
        clean = sorted([x for x in clean if x])[:5000]
        return jsonify({"ok": True, "symbols": clean})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/signals")
@login_required
def api_signals():
    account_id = session.get("tickerall_account_id")
    if not account_id:
        return jsonify({"ok": False, "error": "Connect a broker account first"}), 400
    syms = request.args.get("symbols", "XAUUSD,EURUSD,GBPUSD,USDJPY").split(",")
    syms = [s.strip() for s in syms if s.strip()][:20]
    timeframe = request.args.get("timeframe", "H1")
    try:
        results, errors = scan_symbols(account_id, syms, timeframe)
        return jsonify({"ok": True, "signals": results, "errors": errors})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/api/bot/start", methods=["POST"])
@login_required
def api_bot_start():
    account_id = session.get("tickerall_account_id")
    if not account_id:
        return jsonify({"ok": False, "error": "Connect a broker account first"}), 400
    data = request.get_json(force=True)
    ok, message = bot_runner.start(
        account_id=account_id,
        symbols=[s.strip() for s in data.get("symbols", "XAUUSD") .split(",") if s.strip()],
        timeframe=data.get("timeframe", "H1"),
        risk_pct=float(data.get("risk_pct", 0.5)),
        auto_trade=bool(data.get("auto_trade", False)),
    )
    return jsonify({"ok": ok, "message": message})


@app.route("/api/bot/stop", methods=["POST"])
@login_required
def api_bot_stop():
    ok, message = bot_runner.stop()
    return jsonify({"ok": ok, "message": message})


@app.route("/api/bot/status")
@login_required
def api_bot_status():
    return jsonify(bot_runner.status())


@app.route("/api/scan", methods=["POST"])
@login_required
def api_scan():
    if "image" not in request.files:
        return jsonify({"ok": False, "error": "Upload a chart image or document"}), 400
    f = request.files["image"]
    suffix = os.path.splitext(f.filename or "")[1] or ".png"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        f.save(tmp.name)
        path = tmp.name
    try:
        result = scan_image(path)
        return jsonify({"ok": True, "analysis": result})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    finally:
        try:
            os.unlink(path)
        except Exception:
            pass


@app.route("/api/news")
@login_required
def api_news():
    try:
        r = requests.get("https://nfs.faireconomy.media/ff_calendar_thisweek.json", timeout=15)
        r.raise_for_status()
        raw = r.json()
        events = []
        for e in raw[:200]:
            events.append({
                "title": e.get("title"),
                "country": e.get("country"),
                "date": e.get("date"),
                "impact": e.get("impact"),
                "forecast": e.get("forecast"),
                "previous": e.get("previous"),
            })
        return jsonify({"ok": True, "events": events})
    except Exception as e:
        return jsonify({"ok": False, "error": f"News feed unavailable: {e}", "events": []})


@app.route("/admin/approve/<int:payment_id>", methods=["POST"])
@login_required
@admin_required
def admin_approve(payment_id):
    with db() as conn:
        p = conn.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
        if not p:
            flash("Payment not found.", "error")
            return redirect(url_for("admin"))
        key = "PRR-" + secrets.token_hex(4).upper()
        days = PLANS[p["plan"]]["days"]
        expires = (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()
        conn.execute(
            "INSERT INTO licenses(key,email,plan,expires_at,used) VALUES(?,?,?,?,0)",
            (key, p["email"], p["plan"], expires),
        )
        conn.execute("UPDATE payments SET status='approved' WHERE id=?", (payment_id,))
    sent = send_key_email(p["email"], key, p["plan"])
    flash(f"Approved. Key: {key}. Email sent: {sent}", "success")
    return redirect(url_for("admin"))


@app.errorhandler(404)
def not_found(e):
    return render_template("base.html", page_404=True), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.getenv("PORT", "5000")))
