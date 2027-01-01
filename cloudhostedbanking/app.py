import os
import csv
import io
import sqlite3
import secrets
import time
from collections import defaultdict, deque
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify, Response,
    send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash


# ==========================================================
# APPLICATION CONFIGURATION
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "banking.db")

app = Flask(__name__, static_folder="static")

app.config.update(
    SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    PERMANENT_SESSION_LIFETIME=1800
)

LOGIN_WINDOW_SECONDS = 300
LOGIN_MAX_ATTEMPTS = 5

_login_attempts = defaultdict(deque)


# ==========================================================
# DATABASE CONNECTION
# ==========================================================

def get_db():
    conn = sqlite3.connect(DATABASE, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ==========================================================
# DATABASE INITIALIZATION
# ==========================================================

def init_db():
    conn = get_db()

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_number TEXT UNIQUE NOT NULL,
                customer TEXT NOT NULL,
                account_type TEXT NOT NULL,
                balance REAL DEFAULT 0,
                status TEXT DEFAULT 'Active',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id TEXT UNIQUE NOT NULL,
                customer TEXT NOT NULL,
                transaction_type TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                transaction_date TEXT,
                account_number TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                payment_id TEXT UNIQUE NOT NULL,
                recipient TEXT NOT NULL,
                method TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                payment_date TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Add missing columns to older databases.
        transaction_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(transactions)"
            ).fetchall()
        }

        if "account_number" not in transaction_columns:
            conn.execute(
                "ALTER TABLE transactions ADD COLUMN account_number TEXT"
            )

        if "transaction_date" not in transaction_columns:
            conn.execute(
                "ALTER TABLE transactions ADD COLUMN transaction_date TEXT"
            )

        # Create an administrator account if one does not exist.
        admin_password = os.environ.get("ADMIN_PASSWORD")

        admin = conn.execute(
            "SELECT id FROM admins WHERE username = ?",
            ("admin",)
        ).fetchone()

        if not admin:
            admin_password = admin_password or secrets.token_urlsafe(18)

            conn.execute("""
                INSERT INTO admins (username, password_hash)
                VALUES (?, ?)
            """, (
                "admin",
                generate_password_hash(admin_password)
            ))

            print("\nCloudBank administrator account created.")
            print("Username: admin")
            print(f"Password: {admin_password}")
            print("Save this password securely.\n")

        elif admin_password:
            conn.execute("""
                UPDATE admins
                SET password_hash = ?
                WHERE username = ?
            """, (
                generate_password_hash(admin_password),
                "admin"
            ))

        # Add sample accounts only when the accounts table is empty.
        account_count = conn.execute(
            "SELECT COUNT(*) AS total FROM accounts"
        ).fetchone()["total"]

        if account_count == 0:
            sample_accounts = [
                ("CB100001", "Aarav Sharma", "Savings", 82450, "Active"),
                ("CB100002", "Priya Reddy", "Current", 98000, "Active"),
                ("CB100003", "Rahul Kumar", "Savings", 45200, "Active"),
                ("CB100004", "Sneha Patel", "Salary", 126500, "Active")
            ]

            conn.executemany("""
                INSERT INTO accounts (
                    account_number,
                    customer,
                    account_type,
                    balance,
                    status
                )
                VALUES (?, ?, ?, ?, ?)
            """, sample_accounts)

        conn.commit()

    finally:
        conn.close()


# ==========================================================
# CSRF SECURITY
# ==========================================================

@app.context_processor
def inject_csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)

    return {
        "csrf_token": session["csrf_token"]
    }


@app.before_request
def protect_state_changing_requests():

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):

        supplied_token = (
            request.headers.get("X-CSRFToken")
            or request.form.get("csrf_token", "")
        )

        expected_token = session.get("csrf_token", "")

        if (
            not expected_token
            or not secrets.compare_digest(
                str(supplied_token),
                str(expected_token)
            )
        ):

            if request.path.startswith("/api/"):
                return jsonify({
                    "error": "Invalid or missing CSRF token. Refresh and try again."
                }), 400

            flash(
                "Your session token expired. Please try again.",
                "error"
            )

            return redirect(url_for("login"))


# ==========================================================
# LOGIN AUTHENTICATION
# ==========================================================

def login_required(function):

    @wraps(function)
    def wrapper(*args, **kwargs):

        if not session.get("admin_id"):

            if request.path.startswith("/api/"):
                return jsonify({
                    "error": "Please log in again."
                }), 401

            return redirect(url_for("login"))

        return function(*args, **kwargs)

    return wrapper


# ==========================================================
# CSS AND JAVASCRIPT ROUTES
# ==========================================================

@app.route("/css/<path:filename>")
def css_file(filename):

    return send_from_directory(
        os.path.join(BASE_DIR, "css"),
        filename
    )


@app.route("/javascript/<path:filename>")
def javascript_file(filename):

    return send_from_directory(
        os.path.join(BASE_DIR, "javascript"),
        filename
    )


# ==========================================================
# HOME PAGE
# ==========================================================

@app.route("/")
def home():

    if session.get("admin_id"):
        return redirect(url_for("dashboard"))

    return redirect(url_for("login"))


# ==========================================================
# LOGIN PAGE
# ==========================================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("admin_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":

        client = request.remote_addr or "unknown"
        attempts = _login_attempts[client]
        current_time = time.time()

        while (
            attempts
            and current_time - attempts[0] > LOGIN_WINDOW_SECONDS
        ):
            attempts.popleft()

        if len(attempts) >= LOGIN_MAX_ATTEMPTS:

            flash(
                "Too many login attempts. Wait five minutes and try again.",
                "error"
            )

            return render_template("login.html"), 429

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        username = (
            "admin"
            if email in ("admin", "admin@cloudbank.demo")
            else email
        )

        conn = get_db()

        admin = conn.execute("""
            SELECT *
            FROM admins
            WHERE username = ?
        """, (username,)).fetchone()

        conn.close()

        if admin and check_password_hash(
            admin["password_hash"],
            password
        ):

            attempts.clear()
            session.clear()

            session["admin_id"] = admin["id"]
            session["username"] = admin["username"]
            session.permanent = True

            return redirect(url_for("dashboard"))

        attempts.append(current_time)

        flash(
            "Incorrect email or password.",
            "error"
        )

    return render_template("login.html")


# ==========================================================
# LOGOUT
# ==========================================================

@app.route("/logout", methods=["POST"])
@login_required
def logout():

    session.clear()

    return redirect(url_for("login"))


# ==========================================================
# DASHBOARD
# ==========================================================

@app.route("/dashboard")
@login_required
def dashboard():

    return render_template(
        "index.html",
        username=session.get("username", "Admin"),
        page="dashboard"
    )


# ==========================================================
# ACCOUNTS PAGE
# ==========================================================

@app.route("/accounts")
@login_required
def accounts_page():

    return render_template(
        "accounts.html",
        username=session.get("username", "Admin"),
        page="accounts"
    )


# ==========================================================
# MANAGEMENT PAGE
# ==========================================================

@app.route("/management")
@login_required
def management_page():

    return render_template(
        "management.html",
        username=session.get("username", "Admin"),
        page="management"
    )


# ==========================================================
# TRANSACTIONS PAGE
# ==========================================================

@app.route("/transactions")
@login_required
def transactions_page():

    return render_template(
        "transactions.html",
        username=session.get("username", "Admin"),
        page="transactions"
    )


# ==========================================================
# PAYMENTS PAGE
# ==========================================================

@app.route("/payments")
@login_required
def payments_page():

    return render_template(
        "payments.html",
        username=session.get("username", "Admin"),
        page="payments"
    )


# ==========================================================
# REPORTS PAGE
# ==========================================================

@app.route("/reports")
@login_required
def reports_page():

    return render_template(
        "reports.html",
        username=session.get("username", "Admin"),
        page="reports"
    )


# ==========================================================
# DASHBOARD SUMMARY API
# ==========================================================

@app.route("/api/summary")
@login_required
def summary_api():

    conn = get_db()

    transactions = conn.execute("""
        SELECT
            COUNT(*) AS total,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Deposit'
                    AND status = 'Success'
                    THEN amount ELSE 0
                END
            ), 0) AS deposits,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Withdrawal'
                    AND status = 'Success'
                    THEN amount ELSE 0
                END
            ), 0) AS withdrawals,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Deposit'
                    THEN 1 ELSE 0
                END
            ), 0) AS deposit_count,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Withdrawal'
                    THEN 1 ELSE 0
                END
            ), 0) AS withdrawal_count

        FROM transactions
    """).fetchone()

    accounts = conn.execute("""
        SELECT
            COUNT(*) AS total,
            COALESCE(SUM(balance), 0) AS balance
        FROM accounts
    """).fetchone()

    payments = conn.execute("""
        SELECT COUNT(*) AS total
        FROM payments
    """).fetchone()

    conn.close()

    return jsonify({
        "total_transactions": transactions["total"],
        "total_deposits": transactions["deposits"],
        "total_withdrawals": transactions["withdrawals"],
        "deposit_count": transactions["deposit_count"],
        "withdrawal_count": transactions["withdrawal_count"],
        "total_accounts": accounts["total"],
        "total_balance": accounts["balance"],
        "total_payments": payments["total"]
    })


# ==========================================================
# TRANSACTIONS API
# ==========================================================

@app.route("/api/transactions", methods=["GET", "POST"])
@login_required
def transactions_api():

    if request.method == "GET":

        conn = get_db()

        records = conn.execute("""
            SELECT *
            FROM transactions
            ORDER BY id DESC
        """).fetchall()

        conn.close()

        return jsonify([
            dict(row) for row in records
        ])

    data = request.get_json(silent=True) or {}

    transaction_id = str(
        data.get("transaction_id", "")
    ).strip()

    account_number = str(
        data.get("account_number", "")
    ).strip()

    transaction_type = data.get("transaction_type")
    status = data.get("status")

    if not transaction_id or not account_number:

        return jsonify({
            "error": "Enter transaction ID and select an account."
        }), 400

    if transaction_type not in ("Deposit", "Withdrawal"):

        return jsonify({
            "error": "Invalid transaction type."
        }), 400

    if status not in ("Success", "Pending", "Failed"):

        return jsonify({
            "error": "Invalid transaction status."
        }), 400

    try:

        amount = float(data.get("amount", 0))

        if not 0 < amount < 1_000_000_000:
            raise ValueError

    except (ValueError, TypeError):

        return jsonify({
            "error": "Enter a valid positive amount."
        }), 400

    conn = get_db()

    try:

        conn.execute("BEGIN IMMEDIATE")

        account = conn.execute("""
            SELECT *
            FROM accounts
            WHERE account_number = ?
        """, (account_number,)).fetchone()

        if not account:

            conn.rollback()

            return jsonify({
                "error": "Account not found."
            }), 404

        if account["status"] != "Active":

            conn.rollback()

            return jsonify({
                "error": "This account is not active."
            }), 400

        customer = account["customer"]
        old_balance = float(account["balance"])
        new_balance = old_balance

        # Only successful transactions change account balance.
        if status == "Success":

            if transaction_type == "Withdrawal":

                if old_balance < amount:

                    conn.rollback()

                    return jsonify({
                        "error": "Insufficient balance.",
                        "available_balance": old_balance
                    }), 400

                new_balance = old_balance - amount

            elif transaction_type == "Deposit":

                new_balance = old_balance + amount

            conn.execute("""
                UPDATE accounts
                SET balance = ?
                WHERE account_number = ?
            """, (
                new_balance,
                account_number
            ))

        conn.execute("""
            INSERT INTO transactions (
                transaction_id,
                customer,
                transaction_type,
                amount,
                status,
                transaction_date,
                account_number
            )
            VALUES (?, ?, ?, ?, ?, datetime('now','localtime'), ?)
        """, (
            transaction_id,
            customer,
            transaction_type,
            amount,
            status,
            account_number
        ))

        conn.commit()

        return jsonify({
            "message": "Transaction recorded successfully.",
            "account_number": account_number,
            "customer": customer,
            "old_balance": old_balance,
            "new_balance": new_balance,
            "balance_updated": status == "Success"
        }), 201

    except sqlite3.IntegrityError:

        conn.rollback()

        return jsonify({
            "error": "Transaction ID already exists."
        }), 409

    except sqlite3.Error:

        conn.rollback()
        app.logger.exception("Transaction database error")

        return jsonify({
            "error": "Database error."
        }), 500

    finally:
        conn.close()


# ==========================================================
# ACCOUNTS API
# ==========================================================

@app.route("/api/accounts", methods=["GET", "POST"])
@login_required
def accounts_api():

    conn = get_db()

    if request.method == "GET":

        records = conn.execute("""
            SELECT *
            FROM accounts
            ORDER BY id DESC
        """).fetchall()

        conn.close()

        return jsonify([
            dict(row) for row in records
        ])

    data = request.get_json(silent=True) or {}

    try:

        number = str(
            data.get("account_number", "")
        ).strip()

        customer = str(
            data.get("customer", "")
        ).strip()

        account_type = data.get(
            "account_type",
            "Savings"
        )

        balance = float(
            data.get("balance", 0)
        )

        if (
            not number
            or not customer
            or not 0 <= balance < 1_000_000_000
            or account_type not in (
                "Savings",
                "Current",
                "Salary"
            )
        ):
            raise ValueError

        conn.execute("""
            INSERT INTO accounts (
                account_number,
                customer,
                account_type,
                balance,
                status
            )
            VALUES (?, ?, ?, ?, 'Active')
        """, (
            number,
            customer,
            account_type,
            balance
        ))

        conn.commit()
        conn.close()

        return jsonify({
            "message": "Account created successfully."
        }), 201

    except sqlite3.IntegrityError:

        conn.close()

        return jsonify({
            "error": "Account number already exists."
        }), 409

    except (ValueError, TypeError):

        conn.close()

        return jsonify({
            "error": "Enter valid account details."
        }), 400


# ==========================================================
# PAYMENTS API
# ==========================================================

@app.route("/api/payments", methods=["GET", "POST"])
@login_required
def payments_api():

    conn = get_db()

    if request.method == "GET":

        records = conn.execute("""
            SELECT *
            FROM payments
            ORDER BY id DESC
        """).fetchall()

        conn.close()

        return jsonify([
            dict(row) for row in records
        ])

    data = request.get_json(silent=True) or {}

    recipient = str(
        data.get("recipient", "")
    ).strip()

    method = data.get(
        "method",
        "Bank Transfer"
    )

    try:

        amount = float(
            data.get("amount", 0)
        )

        if (
            not recipient
            or not 0 < amount < 1_000_000_000
            or method not in (
                "Bank Transfer",
                "UPI",
                "Card"
            )
        ):
            raise ValueError

    except (ValueError, TypeError):

        conn.close()

        return jsonify({
            "error": "Invalid payment details."
        }), 400

    payment_id = (
        "CBPAY-" + secrets.token_hex(4).upper()
    )

    try:

        conn.execute("""
            INSERT INTO payments (
                payment_id,
                recipient,
                method,
                amount,
                status
            )
            VALUES (?, ?, ?, ?, 'Demo recorded')
        """, (
            payment_id,
            recipient,
            method,
            amount
        ))

        conn.commit()

    except sqlite3.Error:

        conn.rollback()
        conn.close()

        app.logger.exception("Payment database error")

        return jsonify({
            "error": "Could not record payment."
        }), 500

    conn.close()

    return jsonify({
        "message": "Demo payment recorded. No money transferred.",
        "payment_id": payment_id
    }), 201


# ==========================================================
# REPORTS API
# ==========================================================

@app.route("/api/reports")
@login_required
def reports_api():

    period = request.args.get(
        "period",
        "daily"
    )

    expressions = {
        "daily": "date(transaction_date)",
        "monthly": "strftime('%Y-%m', transaction_date)",
        "yearly": "strftime('%Y', transaction_date)"
    }

    if period not in expressions:
        period = "daily"

    conn = get_db()

    records = conn.execute(f"""
        SELECT
            {expressions[period]} AS period,
            COUNT(*) AS transaction_count,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Deposit'
                    AND status = 'Success'
                    THEN amount ELSE 0
                END
            ), 0) AS deposits,

            COALESCE(SUM(
                CASE
                    WHEN transaction_type = 'Withdrawal'
                    AND status = 'Success'
                    THEN amount ELSE 0
                END
            ), 0) AS withdrawals

        FROM transactions
        GROUP BY period
        ORDER BY period DESC
    """).fetchall()

    conn.close()

    return jsonify([
        dict(row) for row in records
    ])


# ==========================================================
# CHART DATA API
# ==========================================================

@app.route("/api/chart-data")
@login_required
def chart_data_api():

    conn = get_db()

    records = conn.execute("""
        SELECT
            transaction_type,
            COUNT(*) AS total
        FROM transactions
        WHERE status = 'Success'
        GROUP BY transaction_type
    """).fetchall()

    conn.close()

    result = {
        "Deposit": 0,
        "Withdrawal": 0
    }

    for row in records:
        result[row["transaction_type"]] = row["total"]

    return jsonify(result)


# ==========================================================
# CSV EXPORT API
# ==========================================================

@app.route("/api/export")
@login_required
def export_api():

    conn = get_db()

    records = conn.execute("""
        SELECT
            transaction_date,
            transaction_id,
            account_number,
            customer,
            transaction_type,
            amount,
            status
        FROM transactions
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Date & Time",
        "Transaction ID",
        "Account Number",
        "Customer",
        "Type",
        "Amount",
        "Status"
    ])

    for row in records:
        writer.writerow(list(row))

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
            "attachment; filename=CloudBank_Transactions.csv"
        }
    )


# ==========================================================
# SUSPICIOUS TRANSACTIONS API
# ==========================================================

@app.route("/api/suspicious")
@login_required
def suspicious_api():

    conn = get_db()

    records = conn.execute("""
        SELECT *
        FROM transactions
        WHERE amount >= 50000
        AND status != 'Failed'
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    result = []

    for row in records:

        item = dict(row)

        item["reason"] = (
            "Amount is at least Rs. 50,000; review required"
        )

        result.append(item)

    return jsonify(result)


# ==========================================================
# INITIALIZE DATABASE
# ==========================================================

init_db()


# ==========================================================
# RUN APPLICATION
# ==========================================================

if __name__ == "__main__":

    print("CloudBank database initialized.")

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=False
    )