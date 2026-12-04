
import os
from dotenv import load_dotenv
from database import get_connection

load_dotenv()

HOLD_TTL_SECONDS = int(os.getenv("HOLD_TTL_SECONDS", "120"))


# 1. CREATE A TEMPORARY SEAT HOLD
def create_hold(user_id, event_id, seats):
    conn = get_connection()

    try:
        with conn.transaction():

            # Lock the event to protect seat inventory.
            event = conn.execute(
                """
                SELECT id, capacity, held_seats, booked_seats
                FROM events
                WHERE id = %s
                FOR UPDATE
                """,
                (event_id,)
            ).fetchone()

            if not event:
                raise ValueError("Event not found.")

            if seats < 1:
                raise ValueError("Please select at least one seat.")

            # Expire old holds.
            expired = conn.execute(
                """
                UPDATE holds
                SET status = 'expired'
                WHERE event_id = %s
                  AND status = 'active'
                  AND expires_at <= NOW()
                RETURNING seats
                """,
                (event_id,)
            ).fetchall()

            expired_seats = sum(row[0] for row in expired)

            if expired_seats:
                conn.execute(
                    """
                    UPDATE events
                    SET held_seats = held_seats - %s
                    WHERE id = %s
                    """,
                    (expired_seats, event_id)
                )

            # Calculate available seats.
            event = conn.execute(
                """
                SELECT capacity, held_seats, booked_seats
                FROM events
                WHERE id = %s
                """,
                (event_id,)
            ).fetchone()

            available = event[0] - event[1] - event[2]

            if seats > available:
                raise ValueError(
                    f"Only {available} seats are available."
                )

            # Create the hold with an expiry time.
            hold = conn.execute(
                """
                INSERT INTO holds
                    (user_id, event_id, seats, expires_at)
                VALUES
                    (%s, %s, %s,
                     NOW() + (%s * INTERVAL '1 second'))
                RETURNING id, expires_at
                """,
                (user_id, event_id, seats, HOLD_TTL_SECONDS)
            ).fetchone()

            # Increase held seats.
            conn.execute(
                """
                UPDATE events
                SET held_seats = held_seats + %s
                WHERE id = %s
                """,
                (seats, event_id)
            )

            return {
                "hold_id": hold[0],
                "expires_at": hold[1],
                "seats": seats
            }

    finally:
        conn.close()


# 2. CONFIRM A HOLD AND CREATE A BOOKING
def confirm_hold(user_id, hold_id, idempotency_key):

    if not idempotency_key:
        raise ValueError("Idempotency key is required.")

    conn = get_connection()

    try:
        with conn.transaction():

            # Prevent duplicate confirmation requests.
            conn.execute(
                """
                SELECT pg_advisory_xact_lock(
                    hashtextextended(%s, 0)
                )
                """,
                (f"{user_id}:{idempotency_key}",)
            )

            # Check whether this key was already used.
            existing = conn.execute(
                """
                SELECT hold_id, booking_id
                FROM idempotency_keys
                WHERE user_id = %s
                  AND idempotency_key = %s
                """,
                (user_id, idempotency_key)
            ).fetchone()

            if existing:
                if existing[0] != hold_id:
                    raise ValueError(
                        "This key was used for another hold."
                    )

                if existing[1] is None:
                    raise ValueError(
                        "Previous confirmation is incomplete."
                    )

                return existing[1]

            # Find the event belonging to this hold.
            hold_info = conn.execute(
                """
                SELECT event_id
                FROM holds
                WHERE id = %s
                """,
                (hold_id,)
            ).fetchone()

            if not hold_info:
                raise ValueError("Hold not found.")

            event_id = hold_info[0]

            # Lock event inventory.
            event = conn.execute(
                """
                SELECT id
                FROM events
                WHERE id = %s
                FOR UPDATE
                """,
                (event_id,)
            ).fetchone()

            if not event:
                raise ValueError("Event not found.")

            # Expire old holds.
            expired = conn.execute(
                """
                UPDATE holds
                SET status = 'expired'
                WHERE event_id = %s
                  AND status = 'active'
                  AND expires_at <= NOW()
                RETURNING seats
                """,
                (event_id,)
            ).fetchall()

            expired_seats = sum(row[0] for row in expired)

            if expired_seats:
                conn.execute(
                    """
                    UPDATE events
                    SET held_seats = held_seats - %s
                    WHERE id = %s
                    """,
                    (expired_seats, event_id)
                )

            # Check hold ownership and status.
            hold = conn.execute(
                """
                SELECT user_id, seats, status, expires_at
                FROM holds
                WHERE id = %s
                FOR UPDATE
                """,
                (hold_id,)
            ).fetchone()

            if not hold or hold[0] != user_id:
                raise ValueError("You do not own this hold.")

            if hold[2] != "active":
                raise ValueError("This hold is no longer active.")

            current_time = conn.execute(
                "SELECT NOW()"
            ).fetchone()[0]

            if hold[3] <= current_time:
                raise ValueError("This hold has expired.")

            seats = hold[1]

            # Mark the hold as confirmed.
            conn.execute(
                """
                UPDATE holds
                SET status = 'confirmed'
                WHERE id = %s
                """,
                (hold_id,)
            )

            # Move seats from held to booked.
            conn.execute(
                """
                UPDATE events
                SET held_seats = held_seats - %s,
                    booked_seats = booked_seats + %s
                WHERE id = %s
                """,
                (seats, seats, event_id)
            )

            # Create the booking.
            booking = conn.execute(
                """
                INSERT INTO bookings
                    (user_id, event_id, hold_id, seats)
                VALUES (%s, %s, %s, %s)
                RETURNING id
                """,
                (user_id, event_id, hold_id, seats)
            ).fetchone()

            booking_id = booking[0]

            # Save the idempotency key.
            conn.execute(
                """
                INSERT INTO idempotency_keys
                    (user_id, idempotency_key, hold_id, booking_id)
                VALUES (%s, %s, %s, %s)
                """,
                (user_id, idempotency_key, hold_id, booking_id)
            )

            return booking_id

    finally:
        conn.close()


# 3. RELEASE EXPIRED HOLDS
def expire_holds_for_event(event_id):
    conn = get_connection()

    try:
        with conn.transaction():

            # Lock the event row.
            conn.execute(
                """
                SELECT id
                FROM events
                WHERE id = %s
                FOR UPDATE
                """,
                (event_id,)
            )

            # Mark expired holds.
            expired = conn.execute(
                """
                UPDATE holds
                SET status = 'expired'
                WHERE event_id = %s
                  AND status = 'active'
                  AND expires_at <= NOW()
                RETURNING seats
                """,
                (event_id,)
            ).fetchall()

            expired_seats = sum(row[0] for row in expired)

            # Release their seats.
            if expired_seats:
                conn.execute(
                    """
                    UPDATE events
                    SET held_seats = held_seats - %s
                    WHERE id = %s
                    """,
                    (expired_seats, event_id)
                )

            return expired_seats

    finally:
        conn.close()


# 4. CANCEL A CONFIRMED BOOKING
def cancel_booking(user_id, booking_id):
    conn = get_connection()

    try:
        with conn.transaction():

            # Find the event for this booking.
            booking_info = conn.execute(
                """
                SELECT event_id
                FROM bookings
                WHERE id = %s
                """,
                (booking_id,)
            ).fetchone()

            if not booking_info:
                raise ValueError("Booking not found.")

            event_id = booking_info[0]

            # Lock the event inventory.
            conn.execute(
                """
                SELECT id
                FROM events
                WHERE id = %s
                FOR UPDATE
                """,
                (event_id,)
            )

            # Check booking ownership and status.
            booking = conn.execute(
                """
                SELECT seats, status
                FROM bookings
                WHERE id = %s
                  AND user_id = %s
                FOR UPDATE
                """,
                (booking_id, user_id)
            ).fetchone()

            if not booking:
                raise ValueError("You do not own this booking.")

            if booking[1] != "confirmed":
                raise ValueError("Booking is already cancelled.")

            seats = booking[0]

            # Cancel the booking.
            conn.execute(
                """
                UPDATE bookings
                SET status = 'cancelled'
                WHERE id = %s
                """,
                (booking_id,)
            )

            # Release booked seats.
            conn.execute(
                """
                UPDATE events
                SET booked_seats = booked_seats - %s
                WHERE id = %s
                """,
                (seats, event_id)
            )

            return True

    finally:
        conn.close()
