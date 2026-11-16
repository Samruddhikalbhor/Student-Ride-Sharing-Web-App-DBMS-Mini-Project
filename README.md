# UniRide - Student Ride Sharing Web App

A ride-sharing web app for college students, built with **Flask** and **MySQL** as a DBMS mini project. Students register with their roll number and college details, drivers offer rides, passengers request seats, and drivers approve or reject each request.

## Screenshots

### Landing page
![Landing page](screenshots/Intro.png)

### Login
![Login](screenshots/Login.png)

### Registration
![Registration](screenshots/Register.png)

### Dashboard
![Dashboard](screenshots/DashBoard.png)

### Ride requests
![Ride request](screenshots/Request.png)
![Ride request](screenshots/Reqest_.png)

### Pending request approval
![Pending request](screenshots/pending_request.png)

## Features

**Accounts**
- Registration with roll number, college name, email and password (minimum 8 characters)
- Optional restriction to college email domains (set in `.env`)
- Passwords hashed with bcrypt, session-based login and logout
- Landing page for visitors; logged-in users go straight to their dashboard

**Drivers**
- Add vehicles and create rides (route, date, time, seats) with validation:
  future date and time, seats within the vehicle's capacity, vehicle must belong to the driver
- Dashboard with upcoming rides, a status badge (Active with seats left, or Full) and pending requests
- Accept or reject join requests from the dashboard or from a popup on the Profile page
- Delete a ride

**Passengers**
- Search rides by source, destination and date, and see seats left and vehicle details
- Send a join request, then wait for the driver's approval
- Cancel a confirmed seat or a pending request from the Profile page

**Reliability and security**
- Free seats are computed as total capacity minus confirmed passengers
- The ride row is locked while a request is accepted, and capacity is re-checked, so simultaneous accepts cannot overbook a ride
- Only pending requests can be processed, and duplicate pending requests are blocked
- CSRF protection on every form and fetch call (Flask-WTF)
- Parameterized SQL queries, ownership checks on accept and delete, HttpOnly and SameSite session cookies
- Database credentials and the secret key are read from environment variables, not from the code

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, Flask |
| Database | MySQL (mysql-connector-python with a connection pool) |
| Security | bcrypt, Flask-WTF (CSRF), python-dotenv |
| Frontend | Jinja2 templates, HTML, CSS, JavaScript, Bootstrap |

## Database Design

```mermaid
erDiagram
    users ||--o{ vehicle : owns
    users ||--o{ rides : drives
    vehicle ||--o{ rides : used_in
    rides ||--o{ Ride_Participation : has
    users ||--o{ Ride_Participation : joins
    users ||--o{ Ride_Request : sends
    rides ||--o{ Ride_Request : receives
```

| Table | Purpose |
|---|---|
| `users` | Roll number, college, email (unique) and hashed password |
| `vehicle` | A user's vehicles with seat capacity |
| `rides` | A ride offered by a driver: route, date, time, `seats_offered` (total capacity), status |
| `Ride_Request` | A passenger's request for a ride: `pending`, `matched`, `rejected` or `cancelled` |
| `Ride_Participation` | Confirmed (or cancelled) seats; unique per student per ride |

Foreign keys use `ON DELETE CASCADE` (and `SET NULL` for a request's matched ride), and indexes cover ride search and request lookups. `sample_queries.sql` has example queries for reports and viva questions.

## Setup

**Prerequisites:** Python 3.8 or higher, MySQL Server, Git.

1. **Clone the repository**
   ```
   git clone https://github.com/Samruddhikalbhor/Student-Ride-Sharing-Web-App-DBMS-Mini-Project.git
   cd Student-Ride-Sharing-Web-App-DBMS-Mini-Project
   ```

2. **Create and activate a virtual environment**
   ```
   python -m venv venv
   venv\Scripts\activate          # Windows
   source venv/bin/activate       # macOS / Linux
   ```

3. **Install dependencies**
   ```
   pip install -r requirements.txt
   ```

4. **Create the database.** Open the MySQL prompt (`mysql -u root -p`) and run:
   ```
   source /full/path/to/db.sql
   ```
   This creates the `ride_sharing` database and all tables. If you already have an older copy of the database, run `migration.sql` instead (statement by statement).

5. **Create a `.env` file** in the project folder (it is git-ignored, never commit it). See `.env.example`:
   ```
   SECRET_KEY=your-long-random-string
   DB_HOST=localhost
   DB_USER=root
   DB_PASSWORD=your-mysql-password
   DB_NAME=ride_sharing
   PORT=5000
   FLASK_DEBUG=1
   ```
   Generate a secret key with:
   ```
   python -c "import secrets; print(secrets.token_hex(32))"
   ```

6. **Run the app**
   ```
   python app.py
   ```
   Open http://127.0.0.1:5000

## How to Use

1. Register two accounts (for example a driver and a passenger) and log in.
2. **Driver:** add a vehicle, then create a ride.
3. **Passenger:** open Find Rides, search, and send a join request.
4. **Driver:** accept or reject the request from the dashboard. The seat count updates automatically.
5. **Passenger:** cancel the seat from the Profile page if plans change.

## Project Structure

```
.
├── app.py                 # Flask application (routes, validation, database logic)
├── db.sql                 # Database schema
├── migration.sql          # Updates for an existing older database
├── sample_queries.sql     # Example SQL queries
├── requirements.txt       # Python dependencies
├── .env                   # Local secrets (not committed)
├── screenshots/           # Images used in this README
├── static/
│   ├── css/style.css
│   └── js/main.js
└── templates/
    ├── base.html          # Layout with navigation for logged-in pages
    ├── auth_base.html     # Layout for login and register
    ├── home.html          # Landing page
    ├── login.html
    ├── register.html
    ├── dashboard.html
    ├── create_ride.html
    ├── add_vehicle.html
    ├── rides.html         # Find rides
    └── profile.html
```

## Limitations and Future Work

- Email OTP or link verification (today only the optional email-domain check restricts sign-up)
- Admin role and moderation tools
- WebSockets or Server-Sent Events (the driver's Profile page currently polls for new requests every 10 seconds)
- Login rate limiting and automated tests
- Maps and location matching, ratings, notifications, fare splitting

