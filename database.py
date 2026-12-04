import os
import psycopg
from dotenv import load_dotenv

# Load details from .env file
load_dotenv()

# Get database URL
DATABASE_URL = os.getenv("DATABASE_URL")


def get_connection():
    return psycopg.connect(DATABASE_URL)


# Test database connection
if __name__ == "__main__":

    try:
        conn = get_connection()

        print("Supabase PostgreSQL connected successfully!")

        conn.close()

    except Exception as e:
        print("Connection failed:", e)
