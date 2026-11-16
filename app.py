
import logging
import os
import re
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from functools import wraps

import bcrypt
import mysql.connector
from dotenv import load_dotenv
from flask import (Flask, flash, jsonify, redirect, render_template, request,
                   session, url_for)
from flask_wtf.csrf import CSRFError, CSRFProtect
from mysql.connector import Error, errorcode, pooling

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("ridesharing")

# --------------------------------------------------------------------------
# App + security configuration
# --------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and fill it in.")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "0") == "1",  # set 1 behind HTTPS
    PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
)
csrf = CSRFProtect(app)

@app.after_request
def no_store_for_logged_in_pages(resp):
    """Stop the browser Back button from showing a cached page after logout."""
    if "user_id" in session:
        resp.headers["Cache-Control"] = "no-store"
    return resp


JSON_ROUTES = ("/join_ride", "/handle_request", "/delete_ride", "/cancel_participation")


@app.errorhandler(CSRFError)
def handle_csrf_error(_e):
    msg = "Security token missing or expired. Please refresh the page and try again."
    if request.path.startswith(JSON_ROUTES):
        return jsonify({"error": msg}), 400
    flash(msg, "error")
    return redirect(request.referrer or url_for("login"))


# --------------------------------------------------------------------------
# Database (connection pool)
# --------------------------------------------------------------------------
_missing = [k for k in ("DB_USER", "DB_PASSWORD") if os.getenv(k) is None]
if _missing:
    raise RuntimeError("Missing in .env: " + ", ".join(_missing))

pool = pooling.MySQLConnectionPool(
    pool_name="ride_pool",
    pool_size=int(os.getenv("DB_POOL_SIZE", "5")),
    host=os.getenv("DB_HOST", "localhost"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
    database=os.getenv("DB_NAME", "ride_sharing"),
)


@contextmanager
def db():
    """Yield (connection, dict-cursor). Rolls back on error, always returns
    the connection to the pool. Call conn.commit() yourself on success."""
    conn = pool.get_connection()
    cur = conn.cursor(dictionary=True, buffered=True)
    try:
        yield conn, cur
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def json_error(message, status):
    return jsonify({"error": message}), status


# Free seats = total capacity - confirmed passengers (never stored/decremented)
SEATS_LEFT_SQL = (
    "(r.seats_offered - (SELECT COUNT(*) FROM Ride_Participation rp "
    "WHERE rp.ride_id = r.ride_id AND rp.role = 'passenger' "
    "AND rp.status = 'confirmed')) AS seats_left"
)


def passenger_count(cur, ride_id):
    cur.execute(
        "SELECT COUNT(*) AS c FROM Ride_Participation "
        "WHERE ride_id = %s AND role = 'passenger' AND status = 'confirmed'",
        (ride_id,),
    )
    return cur.fetchone()["c"]


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------
EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
ALLOWED_DOMAINS = [d.strip().lower() for d in
                   os.getenv("ALLOWED_EMAIL_DOMAINS", "").split(",") if d.strip()]


def parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_time(value):
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(value, fmt).time()
        except (TypeError, ValueError):
            continue
    return None


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------
@app.route("/")
def home():
    # Landing page is only for visitors who are logged out
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:                 # already logged in: no login page
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if not email or not password:
            flash("Please fill in all fields.", "error")
            return redirect(url_for("login"))
        try:
            with db() as (_conn, cur):
                cur.execute("SELECT id, email, password_hash FROM users WHERE email = %s", (email,))
                user = cur.fetchone()
        except Error:
            log.exception("login query failed")
            flash("Database error occurred.", "error")
            return render_template("login.html")

        if user and bcrypt.checkpw(password.encode("utf-8"), user["password_hash"].encode("utf-8")):
            session.clear()                      # prevents session fixation
            session["user_id"] = user["id"]
            session["email"] = user["email"]
            session.permanent = True
            flash("Login successful!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid email or password.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:                 # already logged in: no register page
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        roll_number = (request.form.get("roll_number") or "").strip()
        college_name = (request.form.get("college_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""

        if not all([roll_number, college_name, email, password]):
            flash("Please fill in all fields.", "error")
            return redirect(url_for("register"))
        if not EMAIL_RE.match(email):
            flash("Invalid email format.", "error")
            return redirect(url_for("register"))
        if ALLOWED_DOMAINS and email.rsplit("@", 1)[1] not in ALLOWED_DOMAINS:
            flash("Please register with your college email address.", "error")
            return redirect(url_for("register"))
        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return redirect(url_for("register"))

        password_hash = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        try:
            with db() as (conn, cur):
                cur.execute("SELECT id FROM users WHERE email = %s OR roll_number = %s",
                            (email, roll_number))
                if cur.fetchone():
                    flash("Email or roll number already exists.", "error")
                    return redirect(url_for("register"))
                cur.execute(
                    "INSERT INTO users (roll_number, college_name, email, password_hash) "
                    "VALUES (%s, %s, %s, %s)",
                    (roll_number, college_name, email, password_hash),
                )
                conn.commit()
            flash("Registration successful! Please login.", "success")
            return redirect(url_for("login"))
        except Error as err:
            if err.errno == errorcode.ER_DUP_ENTRY:   # two sign-ups racing each other
                flash("Email or roll number already exists.", "error")
            else:
                log.exception("register failed")
                flash("Database error occurred.", "error")
    return render_template("register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
@app.route("/dashboard")
@login_required
def dashboard():
    uid = session["user_id"]
    try:
        with db() as (_conn, cur):
            cur.execute(
                f"""SELECT r.*, {SEATS_LEFT_SQL}, u.email AS driver_email,
                           v.vehicle_model, v.vehicle_no
                    FROM rides r
                    JOIN users u ON r.driver_id = u.id
                    JOIN vehicle v ON r.vehicle_id = v.vehicle_id
                    WHERE r.driver_id = %s AND r.ride_date >= CURDATE()
                    ORDER BY r.ride_date, r.ride_time""", (uid,))
            rides = cur.fetchall()

            cur.execute("SELECT * FROM vehicle WHERE user_id = %s", (uid,))
            vehicles = cur.fetchall()

            cur.execute(
                """SELECT rr.*, u.email AS passenger_email, r.source_location,
                          r.destination_location, r.ride_date, r.ride_time,
                          v.vehicle_model, v.vehicle_no
                   FROM Ride_Request rr
                   JOIN rides r ON rr.matched_ride_id = r.ride_id
                   JOIN users u ON rr.passenger_id = u.id
                   JOIN vehicle v ON r.vehicle_id = v.vehicle_id
                   WHERE r.driver_id = %s AND rr.status = 'pending'
                   ORDER BY rr.created_at DESC""", (uid,))
            requests_ = cur.fetchall()
        return render_template("dashboard.html", rides=rides, vehicles=vehicles, requests=requests_)
    except Error:
        log.exception("dashboard failed")
        flash("Error fetching dashboard data.", "error")
        return render_template("dashboard.html", rides=[], vehicles=[], requests=[])


@app.route("/create_ride", methods=["GET", "POST"])
@login_required
def create_ride():
    uid = session["user_id"]
    if request.method == "GET":
        try:
            with db() as (_c, cur):
                cur.execute("SELECT * FROM vehicle WHERE user_id = %s", (uid,))
                vehicles = cur.fetchall()
        except Error:
            log.exception("create_ride GET failed")
            flash("Error fetching vehicles.", "error")
            vehicles = []
        return render_template("create_ride.html", vehicles=vehicles)

    source = (request.form.get("source") or "").strip()
    destination = (request.form.get("destination") or "").strip()
    ride_date = parse_date(request.form.get("ride_date"))
    ride_time = parse_time(request.form.get("ride_time"))
    try:
        seats = int(request.form.get("seats_offered", ""))
        vehicle_id = int(request.form.get("vehicle_id", ""))
    except ValueError:
        flash("Seats and vehicle must be valid numbers.", "error")
        return redirect(url_for("create_ride"))

    if not source or not destination or not ride_date or not ride_time:
        flash("Please fill in all fields with valid values.", "error")
        return redirect(url_for("create_ride"))
    if source.lower() == destination.lower():
        flash("Source and destination must be different.", "error")
        return redirect(url_for("create_ride"))
    if datetime.combine(ride_date, ride_time) < datetime.now():
        flash("Ride date and time must be in the future.", "error")
        return redirect(url_for("create_ride"))

    try:
        with db() as (conn, cur):
            # the vehicle must belong to the logged-in user
            cur.execute("SELECT seats_available FROM vehicle WHERE vehicle_id = %s AND user_id = %s",
                        (vehicle_id, uid))
            vehicle = cur.fetchone()
            if not vehicle:
                flash("Invalid vehicle selected.", "error")
                return redirect(url_for("create_ride"))
            if seats < 1 or seats > vehicle["seats_available"]:
                flash(f"Seats offered must be between 1 and {vehicle['seats_available']}.", "error")
                return redirect(url_for("create_ride"))

            cur.execute(
                """INSERT INTO rides (driver_id, vehicle_id, source_location,
                       destination_location, ride_date, ride_time, seats_offered)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (uid, vehicle_id, source, destination, ride_date, ride_time, seats))
            conn.commit()
        flash("Ride created successfully!", "success")
        return redirect(url_for("dashboard"))
    except Error:
        log.exception("create_ride failed")
        flash("Error creating ride.", "error")
        return redirect(url_for("create_ride"))


@app.route("/rides")
@login_required
def view_rides():
    try:
        with db() as (_c, cur):
            cur.execute(
                f"""SELECT r.*, {SEATS_LEFT_SQL}, u.email AS driver_email,
                           v.vehicle_model, v.vehicle_no
                    FROM rides r
                    JOIN users u ON r.driver_id = u.id
                    JOIN vehicle v ON r.vehicle_id = v.vehicle_id
                    WHERE r.ride_date >= CURDATE() AND r.status = 'active'
                    ORDER BY r.ride_date, r.ride_time""")
            rides = cur.fetchall()
        return render_template("rides.html", rides=rides)
    except Error:
        log.exception("view_rides failed")
        flash("Error fetching rides.", "error")
        return render_template("rides.html", rides=[])


@app.route("/search_rides", methods=["GET"])
@login_required
def search_rides():
    source = request.args.get("source", "").strip()
    destination = request.args.get("destination", "").strip()
    date_str = request.args.get("date", "").strip()

    query = f"""SELECT r.*, {SEATS_LEFT_SQL}, u.email AS driver_email,
                       v.vehicle_model, v.vehicle_no
                FROM rides r
                JOIN users u ON r.driver_id = u.id
                JOIN vehicle v ON r.vehicle_id = v.vehicle_id
                WHERE r.status = 'active'"""
    params = []
    if source:
        query += " AND r.source_location LIKE %s"
        params.append(f"%{source}%")
    if destination:
        query += " AND r.destination_location LIKE %s"
        params.append(f"%{destination}%")
    if date_str and parse_date(date_str):
        query += " AND r.ride_date = %s"
        params.append(date_str)
    else:
        query += " AND r.ride_date >= CURDATE()"      # hide past rides by default
    query += " ORDER BY r.ride_date, r.ride_time"

    try:
        with db() as (_c, cur):
            cur.execute(query, tuple(params))
            rides = cur.fetchall()
    except Error:
        log.exception("search_rides failed")
        flash("Error searching rides.", "error")
        rides = []
    return render_template("rides.html", rides=rides)


@app.route("/profile")
@login_required
def profile():
    uid = session["user_id"]
    try:
        with db() as (_c, cur):
            # never send password_hash to the template
            cur.execute("SELECT id, roll_number, college_name, email, created_at FROM users WHERE id = %s", (uid,))
            user = cur.fetchone()
            cur.execute("SELECT * FROM vehicle WHERE user_id = %s", (uid,))
            vehicles = cur.fetchall()
            cur.execute(
                """SELECT r.*, COUNT(rp.participation_id) AS passengers
                   FROM rides r
                   LEFT JOIN Ride_Participation rp
                          ON r.ride_id = rp.ride_id AND rp.role = 'passenger'
                          AND rp.status = 'confirmed'
                   WHERE r.driver_id = %s
                   GROUP BY r.ride_id""", (uid,))
            driver_rides = cur.fetchall()
            cur.execute(
                """SELECT r.*, u.email AS driver_email
                   FROM rides r
                   JOIN Ride_Participation rp ON r.ride_id = rp.ride_id
                   JOIN users u ON r.driver_id = u.id
                   WHERE rp.student_id = %s AND rp.role = 'passenger'
                     AND rp.status = 'confirmed'""", (uid,))
            passenger_rides = cur.fetchall()
        return render_template("profile.html", user=user, vehicles=vehicles,
                               driver_rides=driver_rides, passenger_rides=passenger_rides)
    except Error:
        log.exception("profile failed")
        flash("Error fetching profile data.", "error")
        return redirect(url_for("dashboard"))


@app.route("/add_vehicle", methods=["GET", "POST"])
@login_required
def add_vehicle():
    if request.method == "GET":
        return render_template("add_vehicle.html")

    vehicle_no = (request.form.get("vehicle_no") or "").strip().upper()
    vehicle_model = (request.form.get("vehicle_model") or "").strip()
    if not vehicle_no or not vehicle_model:
        flash("Please fill in all fields", "error")
        return redirect(url_for("add_vehicle"))
    try:
        seats = int(request.form.get("seats_available", ""))
    except ValueError:
        flash("Invalid number of seats", "error")
        return redirect(url_for("add_vehicle"))
    if not 1 <= seats <= 10:
        flash("Number of seats must be between 1 and 10", "error")
        return redirect(url_for("add_vehicle"))

    try:
        with db() as (conn, cur):
            cur.execute("SELECT vehicle_id FROM vehicle WHERE vehicle_no = %s", (vehicle_no,))
            if cur.fetchone():
                flash("Vehicle with this number already exists", "error")
                return redirect(url_for("add_vehicle"))
            cur.execute(
                "INSERT INTO vehicle (user_id, vehicle_no, vehicle_model, seats_available) "
                "VALUES (%s, %s, %s, %s)",
                (session["user_id"], vehicle_no, vehicle_model, seats))
            conn.commit()
        flash("Vehicle added successfully!", "success")
        return redirect(url_for("dashboard"))
    except Error:
        log.exception("add_vehicle failed")
        flash("Error adding vehicle.", "error")
        return redirect(url_for("add_vehicle"))


# --------------------------------------------------------------------------
# JSON actions
# --------------------------------------------------------------------------
@app.route("/join_ride", methods=["POST"])
@login_required
def join_ride():
    data = request.get_json(silent=True) or {}
    try:
        ride_id = int(data.get("ride_id"))
    except (TypeError, ValueError):
        return json_error("Ride ID is required", 400)
    uid = session["user_id"]

    try:
        with db() as (conn, cur):
            cur.execute(
                "SELECT ride_id, driver_id, source_location, destination_location, "
                "ride_date, ride_time, seats_offered, status FROM rides WHERE ride_id = %s", (ride_id,))
            ride = cur.fetchone()
            if not ride:
                return json_error("Ride not found", 404)
            if ride["status"] != "active":
                return json_error("This ride is no longer active", 400)
            if ride["driver_id"] == uid:
                return json_error("You cannot request to join your own ride", 400)
            if ride["ride_date"] < date.today():
                return json_error("This ride has already taken place", 400)
            if passenger_count(cur, ride_id) >= ride["seats_offered"]:
                return json_error("No seats available", 400)

            cur.execute("SELECT 1 FROM Ride_Participation WHERE ride_id = %s AND student_id = %s "
                        "AND status = 'confirmed'", (ride_id, uid))
            if cur.fetchone():
                return json_error("You have already joined this ride", 400)

            cur.execute(
                "SELECT 1 FROM Ride_Request WHERE passenger_id = %s AND matched_ride_id = %s "
                "AND status = 'pending'", (uid, ride_id))
            if cur.fetchone():
                return json_error("You already have a pending request for this ride", 400)

            cur.execute(
                """INSERT INTO Ride_Request
                       (passenger_id, rider_source, rider_destination, preferred_date,
                        preferred_time, status, matched_ride_id)
                   VALUES (%s, %s, %s, %s, %s, 'pending', %s)""",
                (uid, ride["source_location"], ride["destination_location"],
                 ride["ride_date"], ride["ride_time"], ride_id))
            conn.commit()
        return jsonify({"message": "Join request sent successfully"})
    except Error:
        log.exception("join_ride failed")
        return json_error("Something went wrong. Please try again.", 500)


@app.route("/handle_request", methods=["POST"])
@login_required
def handle_request():
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    try:
        request_id = int(data.get("request_id"))
        ride_id = int(data.get("ride_id"))
    except (TypeError, ValueError):
        return json_error("Missing required parameters", 400)
    if action not in ("accept", "reject"):
        return json_error("Invalid action", 400)

    try:
        with db() as (conn, cur):
            # Lock the ride row: concurrent accepts for this ride now queue up
            cur.execute("SELECT driver_id, seats_offered FROM rides WHERE ride_id = %s FOR UPDATE",
                        (ride_id,))
            ride = cur.fetchone()
            if not ride or ride["driver_id"] != session["user_id"]:
                return json_error("Unauthorized", 403)

            cur.execute(
                "SELECT passenger_id, status FROM Ride_Request "
                "WHERE request_id = %s AND matched_ride_id = %s FOR UPDATE",
                (request_id, ride_id))
            req = cur.fetchone()
            if not req:
                return json_error("Request not found", 404)
            if req["status"] != "pending":
                return json_error("Request already processed", 409)

            passenger_id = req["passenger_id"]

            if action == "accept":
                if passenger_count(cur, ride_id) >= ride["seats_offered"]:
                    return json_error("No seats left on this ride", 409)
                cur.execute("SELECT participation_id FROM Ride_Participation "
                            "WHERE ride_id = %s AND student_id = %s", (ride_id, passenger_id))
                existing = cur.fetchone()
                if existing:      # e.g. a seat the passenger cancelled earlier
                    cur.execute("UPDATE Ride_Participation SET status = 'confirmed', "
                                "role = 'passenger' WHERE participation_id = %s",
                                (existing["participation_id"],))
                else:
                    cur.execute(
                        "INSERT INTO Ride_Participation (ride_id, student_id, role, status) "
                        "VALUES (%s, %s, 'passenger', 'confirmed')", (ride_id, passenger_id))
                cur.execute("UPDATE Ride_Request SET status = 'matched', driver_accepted = TRUE "
                            "WHERE request_id = %s", (request_id,))
                # drop the passenger's other pending requests for this ride
                cur.execute(
                    "UPDATE Ride_Request SET status = 'rejected' "
                    "WHERE passenger_id = %s AND matched_ride_id = %s "
                    "AND request_id != %s AND status = 'pending'",
                    (passenger_id, ride_id, request_id))
            else:
                cur.execute("UPDATE Ride_Request SET status = 'rejected' WHERE request_id = %s",
                            (request_id,))
            conn.commit()
        return jsonify({"message": f"Request {action}ed successfully"})
    except Error:
        log.exception("handle_request failed")
        return json_error("Something went wrong. Please try again.", 500)


@app.route("/cancel_participation", methods=["POST"])
@login_required
def cancel_participation():
    """Passenger cancels their seat (or withdraws a pending request)."""
    data = request.get_json(silent=True) or {}
    try:
        ride_id = int(data.get("ride_id"))
    except (TypeError, ValueError):
        return json_error("Ride ID is required", 400)
    uid = session["user_id"]

    try:
        with db() as (conn, cur):
            cur.execute("SELECT ride_id FROM rides WHERE ride_id = %s FOR UPDATE", (ride_id,))
            if not cur.fetchone():
                return json_error("Ride not found", 404)
            cur.execute(
                "UPDATE Ride_Participation SET status = 'cancelled' "
                "WHERE ride_id = %s AND student_id = %s AND role = 'passenger' "
                "AND status = 'confirmed'", (ride_id, uid))
            cancelled_seat = cur.rowcount
            cur.execute(
                "UPDATE Ride_Request SET status = 'cancelled' "
                "WHERE passenger_id = %s AND matched_ride_id = %s "
                "AND status IN ('pending', 'matched')", (uid, ride_id))
            cancelled_req = cur.rowcount
            if cancelled_seat + cancelled_req == 0:
                conn.rollback()
                return json_error("You have no booking or request for this ride", 404)
            conn.commit()      # free seats are computed, so the seat is available again
        return jsonify({"message": "Booking cancelled"})
    except Error:
        log.exception("cancel_participation failed")
        return json_error("Something went wrong. Please try again.", 500)


@app.route("/get_pending_requests")
@login_required
def get_pending_requests():
    try:
        with db() as (_c, cur):
            cur.execute(
                """SELECT rr.*, u.email AS passenger_email
                   FROM Ride_Request rr
                   JOIN rides r ON rr.matched_ride_id = r.ride_id
                   JOIN users u ON rr.passenger_id = u.id
                   WHERE r.driver_id = %s AND rr.status = 'pending'
                   ORDER BY rr.created_at DESC""", (session["user_id"],))
            return jsonify({"requests": cur.fetchall()})
    except Error:
        log.exception("get_pending_requests failed")
        return json_error("Something went wrong. Please try again.", 500)


@app.route("/delete_ride/<int:ride_id>", methods=["DELETE"])
@login_required
def delete_ride(ride_id):
    try:
        with db() as (conn, cur):
            cur.execute("SELECT driver_id FROM rides WHERE ride_id = %s FOR UPDATE", (ride_id,))
            ride = cur.fetchone()
            if not ride or ride["driver_id"] != session["user_id"]:
                return json_error("Unauthorized", 403)
            # children first (or add ON DELETE CASCADE, see migration.sql)
            cur.execute("DELETE FROM Ride_Request WHERE matched_ride_id = %s", (ride_id,))
            cur.execute("DELETE FROM Ride_Participation WHERE ride_id = %s", (ride_id,))
            cur.execute("DELETE FROM rides WHERE ride_id = %s AND driver_id = %s",
                        (ride_id, session["user_id"]))
            if cur.rowcount == 0:
                conn.rollback()
                return json_error("Ride not found or already deleted", 404)
            conn.commit()
        return jsonify({"message": "Ride deleted successfully"})
    except Error:
        log.exception("delete_ride failed")
        return json_error("Something went wrong. Please try again.", 500)


if __name__ == "__main__":
    # Debug mode only when explicitly enabled: FLASK_DEBUG=1
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", host="127.0.0.1",
            port=int(os.getenv("PORT", "5000")))
