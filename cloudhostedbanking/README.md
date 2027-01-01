# CloudBank Analytics

CloudBank Analytics is a Flask-based cloud-hosted banking
management demonstration project.

## Features

- Administrator login
- Password hashing
- CSRF protection
- Login attempt throttling
- Customer account management
- Deposit and withdrawal transaction records
- Simulated payment records
- Daily, monthly and yearly transaction reports
- Transaction CSV export
- Suspicious transaction alerts
- Dashboard charts and transaction summaries

## Technologies

- Python
- Flask
- SQLite
- HTML
- CSS
- JavaScript
- Chart.js

## Installation

Install Python 3.10 or later.

Open the project directory in the terminal.

Create a virtual environment:

    python -m venv .venv

Install dependencies:

    .venv\Scripts\python.exe -m pip install -r requirements.txt

Set the administrator password in PowerShell:

    $env:ADMIN_PASSWORD = "ChooseYourStrongPassword"

Set a Flask secret key:

    $env:FLASK_SECRET_KEY = (python -c "import secrets; print(secrets.token_hex(32))")

Start the application:

    .venv\Scripts\python.exe app.py

Open the application:

    http://127.0.0.1:5000

## Login

Username:

    admin

Password:

    The password supplied through ADMIN_PASSWORD.

If no ADMIN_PASSWORD is supplied on first initialization,
the application generates a password and prints it in the terminal.

## Important

This is an academic demonstration project.

Payment records are simulated. The application does not
transfer real money or connect to actual banking networks.

Do not use this application to store real customer banking
information or deploy it as a production banking system.