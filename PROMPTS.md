# AI Prompts and Development Log

## Project
Event Booking System – Limited Capacity Events

## Technology Stack
- Python
- Flask
- PostgreSQL (Supabase)
- HTML
- CSS
- GitHub
- Render

## AI Assistance and Prompts

### 1. Project Understanding
Prompt:
Explain the limited-capacity event booking assignment
and guide me through the implementation as a beginner.

### 2. Database Setup
Prompt:
Help me create PostgreSQL tables for users, events,
holds, bookings and idempotency keys.

### 3. Booking Backend
Prompt:
Help me implement seat reservation, temporary holds,
booking confirmation, cancellation and hold expiry
using Flask and PostgreSQL.

### 4. Concurrency and Inventory
Prompt:
Explain how to prevent overselling using database
transactions, row locking and capacity constraints.

### 5. Idempotency
Prompt:
Help me implement idempotent booking confirmation
so repeated requests with the same key return
the same booking.

### 6. Deployment
Prompt:
Guide me step by step to upload my Flask project
to GitHub and deploy it using Render.

## Issues and Corrections

1. Git was initially not installed. Installed Git
   for Windows and verified it using git --version.

2. The .gitignore file was missing. Created it to
   prevent uploading environment secrets and
   virtual environment files.

3. The Flask secret key was initially a placeholder.
   Generated a secure random key and configured it
   through environment variables.

4. Idempotency was tested by confirming the same
   hold twice with the same key. Both attempts
   returned the same booking ID.

5. Inventory was checked against active holds and
   confirmed bookings using PostgreSQL queries.

## Testing
- User registration and login
- Event creation
- Seat reservation
- Booking confirmation
- Booking cancellation
- Hold expiration
- Idempotency verification
- Inventory reconciliation

## Deployment
The application was deployed using Render.
The database is hosted on Supabase.