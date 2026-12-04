from flask import Flask, render_template, request, redirect, url_for, session
from database import get_connection
from booking import (
    create_hold,
    confirm_hold,
    cancel_booking,
    expire_holds_for_event
)
import uuid
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv
import os

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")


# HOME PAGE
@app.route("/")
def home():

    if "user_id" in session:
        return f"""
        <h1>Welcome, {session['user_name']}!</h1>
        <a href='/dashboard'>Dashboard</a><br>
        <a href='/logout'>Logout</a>
        """

    return """
    <h1>Event Booking System</h1>
    <a href='/register'>Register</a><br>
    <a href='/login'>Login</a>
    """


# USER REGISTRATION
@app.route("/register", methods=["GET", "POST"])
def register():

    message = ""

    if request.method == "POST":

        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if not name or len(password) < 8:
            message = "Enter a name and password with at least 8 characters."
            return render_template("register.html", message=message)

        password_hash = generate_password_hash(password)
        conn = get_connection()

        try:
            conn.execute(
                """
                INSERT INTO users (name, email, password_hash)
                VALUES (%s, %s, %s)
                """,
                (name, email, password_hash)
            )

            conn.commit()
            message = "Registration successful! You can now login."

        except Exception as e:
            conn.rollback()
            print("Registration error:", e)
            message = "Registration failed. Email may already exist."

        finally:
            conn.close()

    return render_template("register.html", message=message)


# USER LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():

    message = ""

    if request.method == "POST":

        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_connection()

        try:
            user = conn.execute(
                """
                SELECT id, name, email, password_hash, role
                FROM users
                WHERE email = %s
                """,
                (email,)
            ).fetchone()

            if user and check_password_hash(user[3], password):

                session.clear()
                session["user_id"] = user[0]
                session["user_name"] = user[1]
                session["user_role"] = user[4]

                return redirect(url_for("dashboard"))

            message = "Invalid email or password."

        finally:
            conn.close()

    return render_template("login.html", message=message)


# DASHBOARD
@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    return f"""
    <h1>Welcome to your Dashboard, {session['user_name']}!</h1>

    <p>You are successfully logged in.</p>

    <a href='/create-event'>Create Event</a><br><br>

    <a href='/events'>View All Events</a><br><br>

    <a href='/logout'>Logout</a>
    """


# USER LOGOUT
@app.route("/logout")
def logout():

    session.clear()
    return redirect(url_for("home"))


# CREATE EVENT
@app.route("/create-event", methods=["GET", "POST"])
def create_event():

    if "user_id" not in session:
        return redirect(url_for("login"))

    if session.get("user_role") != "organiser":
        return "Access denied. Only organisers can create events.", 403

    message = ""

    if request.method == "POST":

        name = request.form["name"].strip()

        try:
            capacity = int(request.form["capacity"])

            if not name or capacity <= 0:
                message = "Enter a valid event name and capacity."

            else:
                conn = get_connection()

                try:
                    conn.execute(
                        """
                        INSERT INTO events (name, capacity, created_by)
                        VALUES (%s, %s, %s)
                        """,
                        (name, capacity, session["user_id"])
                    )

                    conn.commit()
                    message = "Event created successfully!"

                except Exception as e:
                    conn.rollback()
                    print("Event creation error:", e)
                    message = "Could not create event."

                finally:
                    conn.close()

        except ValueError:
            message = "Capacity must be a valid number."

    return render_template("create_event.html", message=message)


# VIEW ALL EVENTS

@app.route("/events")
def events():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_connection()

    try:
        event_ids = conn.execute(
            "SELECT id FROM events"
        ).fetchall()

    finally:
        conn.close()

    for event in event_ids:
        expire_holds_for_event(event[0])

    conn = get_connection()

    try:
        events = conn.execute(
            """
            SELECT
                id,
                name,
                capacity,
                held_seats,
                booked_seats
            FROM events
            ORDER BY created_at DESC
            """
        ).fetchall()

    finally:
        conn.close()

    return render_template(
        "events.html",
        events=events
    )


# CREATE TEMPORARY SEAT HOLD
@app.route("/hold/<int:event_id>", methods=["POST"])
def hold_seats(event_id):

    if "user_id" not in session:
        return redirect(url_for("login"))


    try:
        seats = int(request.form["seats"])

        hold = create_hold(
            user_id=session["user_id"],
            event_id=event_id,
            seats=seats
        )

       
        return f"""
        <h1>Seats Held Successfully!</h1>

        <p>Hold ID: {hold['hold_id']}</p>
        <p>Seats Reserved: {hold['seats']}</p>
        <p>Expires At: {hold['expires_at']}</p>

        <form method="POST"
              action="/confirm/{hold['hold_id']}">

            <input
                type="hidden"
                name="idempotency_key"
                value="{uuid.uuid4()}"
            >

            <button type="submit">Confirm Booking</button>

        </form>

        <a href="/events">Back to Events</a>
        """


    except ValueError as e:
        return f"""
        <h1>Unable to Reserve Seats</h1>
        <p>{e}</p>
        <a href="/events">Back to Events</a>
        """

    except Exception as e:
        print("Hold error:", e)
        return "Something went wrong while reserving seats.", 500
    
    

# CONFIRM BOOKING
@app.route("/confirm/<int:hold_id>", methods=["POST"])
def confirm_booking(hold_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    idempotency_key = request.form.get("idempotency_key")

    try:
        booking_id = confirm_hold(
            user_id=session["user_id"],
            hold_id=hold_id,
            idempotency_key=idempotency_key
        )

        return f"""
        <h1>Booking Confirmed Successfully!</h1>
        <p>Your Booking ID is: {booking_id}</p>
        <a href="/events">View Events</a><br>
        <a href="/dashboard">Dashboard</a>
        """

    except ValueError as e:
        return f"""
        <h1>Booking Failed</h1>
        <p>{e}</p>
        <a href="/events">Back to Events</a>
        """

    except Exception as e:
        print("Booking confirmation error:", e)
        return "Something went wrong while confirming your booking.", 500
    
    
# MY BOOKINGS
@app.route("/my-bookings")
def my_bookings():

    if "user_id" not in session:
        return redirect(url_for("login"))

    conn = get_connection()

    try:
        bookings = conn.execute(
            """
            SELECT
                b.id,
                e.name,
                b.seats,
                b.status,
                b.created_at
            FROM bookings b
            JOIN events e ON b.event_id = e.id
            WHERE b.user_id = %s
            ORDER BY b.created_at DESC
            """,
            (session["user_id"],)
        ).fetchall()

    finally:
        conn.close()

    return render_template(
        "my_bookings.html",
        bookings=bookings
    )



# CANCEL BOOKING
@app.route("/cancel-booking/<int:booking_id>", methods=["POST"])
def cancel_my_booking(booking_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    try:
        cancel_booking(
            user_id=session["user_id"],
            booking_id=booking_id
        )

        return """
        <h1>Booking Cancelled Successfully!</h1>
        <p>Your seats are now available again.</p>
        <a href="/my-bookings">My Bookings</a>
        <br>
        <a href="/events">View Events</a>
        """

    except ValueError as e:
        return f"<h1>Cancellation Failed</h1><p>{e}</p>", 400

    except Exception as e:
        print("Cancellation error:", e)
        return "Something went wrong.", 500



# START APPLICATION
if __name__ == "__main__":
    app.run(debug=True)
