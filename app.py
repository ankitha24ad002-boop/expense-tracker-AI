print("RUNNING CORRECT APP.PY FILE")
from flask import Flask, render_template, request, redirect, session, jsonify
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build
import base64
from bs4 import BeautifulSoup
from google.oauth2.credentials import Credentials
import os
import math
from PIL import Image
import uuid
import pytesseract
import re
from datetime import datetime
from collections import defaultdict
import json
print("RUNNING FILE:", os.path.abspath(__file__))
# Gemini
import google.generativeai as genai

tesseract_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
if os.path.exists(tesseract_path):
    pytesseract.pytesseract.tesseract_cmd = tesseract_path

# FIREBASE ADMIN
import firebase_admin
from firebase_admin import firestore
from firebase_admin import credentials, auth
from dotenv import load_dotenv
load_dotenv()
# ---------------- INIT ----------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024 
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-only-change-me")

# ----- Firebase Admin Init---------
firebase_key_path = os.path.join(BASE_DIR, "firebase_key.json")
firebase_service_account = os.getenv("FIREBASE_SERVICE_ACCOUNT")
if firebase_service_account:
    try:
        cred = credentials.Certificate(json.loads(firebase_service_account))
    except (json.JSONDecodeError, ValueError) as e:
        print("Invalid FIREBASE_SERVICE_ACCOUNT configuration:", e)
        cred = None
elif os.path.exists(firebase_key_path):
    cred = credentials.Certificate(firebase_key_path)
else:
    cred = None

if cred is not None:
    if not firebase_admin._apps:
        firebase_admin.initialize_app(cred)
    db = firestore.client()
else:
    print("Missing firebase_key.json. Firebase features will not work until the file is added.")
    db = None


def require_db():
    if db is None:
        raise RuntimeError("Firebase is not configured.")
    return db


def firebase_web_config():
    default_config = {
        "apiKey": "AIzaSyBQ5wdq7jMUbHBLvk6Cjr_vJRgkJQL1T14",
        "authDomain": "expense-tracker-7544d.firebaseapp.com",
        "projectId": "expense-tracker-7544d",
        "storageBucket": "expense-tracker-7544d.firebasestorage.app",
        "messagingSenderId": "342137768847",
        "appId": "1:342137768847:web:1e36b5e6c7e62d5b92d9fa",
        "measurementId": "G-XZ8YJQR43S",
    }
    try:
        config = json.loads(
            os.getenv("FIREBASE_WEB_CONFIG", json.dumps(default_config))
        )
    except json.JSONDecodeError:
        config = {}
    return config if isinstance(config, dict) else {}


def demo_dashboard_context(user_email=""):
    sample_expenses = [
        {"id": "demo-1", "date": datetime.now().strftime("%Y-%m-%d"), "description": "Groceries", "category": "Food", "amount": 850.0},
        {"id": "demo-2", "date": datetime.now().strftime("%Y-%m-%d"), "description": "Internet Bill", "category": "Utilities", "amount": 1250.0},
        {"id": "demo-3", "date": datetime.now().strftime("%Y-%m-%d"), "description": "Fuel", "category": "Travel", "amount": 680.0},
    ]
    current_month = datetime.now().strftime("%Y-%m")
    category_totals = {"Food": 850.0, "Utilities": 1250.0, "Travel": 680.0}
    monthly_expenses = {current_month: 2780.0}
    monthly_income = {current_month: 42000.0}
    forecast = {current_month: 2780.0, "Future-1": 3100.0, "Future-2": 3380.0, "Future-3": 3680.0}
    total_income = 42000.0
    total_expense = 2780.0
    balance = total_income - total_expense
    savings = round((balance / total_income) * 100, 1) if total_income > 0 else 0
    return {
        "user_email": user_email or "demo@finGuru.app",
        "pending_transactions": [],
        "expenses": sample_expenses,
        "category_totals": category_totals,
        "monthly_expenses": monthly_expenses,
        "monthly_income": monthly_income,
        "forecast": forecast,
        "total_income": total_income,
        "total_expense": total_expense,
        "total_credits": 0,
        "balance": balance,
        "savings": savings,
        "insights": [
            "* 📊 Your overall spending pattern looks stable.",
            "* 💰 You are saving a good percentage this month.",
            "* 🏷️ Keep an eye on utilities and travel costs.",
        ],
        "alerts": [],
        "alerts_data": [],
        "service_mode": "demo",
    }

# ---------------- GMAIL CONFIG ----------------

os.environ["OAUTHLIB_INSECURE_TRANSPORT"] = "1"

CLIENT_SECRETS_FILE = os.path.join(BASE_DIR, "credentials.json")

SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly'
]

# ---------------- CONNECT GMAIL ----------------

@app.route("/connect_gmail")
def connect_gmail():

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri="http://127.0.0.1:5000/oauth2callback"
    )
    # IMPORTANT
    flow.code_verifier = os.urandom(32).hex()

    authorization_url, state = flow.authorization_url(
        access_type='offline',
        include_granted_scopes='true'
    )
    # SAVE SESSION DATA
    session["state"] = state
    session["code_verifier"] = flow.code_verifier

    return redirect(authorization_url)

# ---------------- CALLBACK ----------------

@app.route("/oauth2callback")
def oauth2callback():
    state = session.get("state")
    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        state=state,
        redirect_uri="http://127.0.0.1:5000/oauth2callback"
    )
    # RESTORE CODE VERIFIER
    flow.code_verifier = session.get("code_verifier")

    flow.fetch_token(
        authorization_response=request.url
    )
    credentials = flow.credentials
    # SAVE CREDENTIALS
    session["gmail_credentials"] = {
        "token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_uri": credentials.token_uri,
        "client_id": credentials.client_id,
        "client_secret": credentials.client_secret,
        "scopes": credentials.scopes
    }
    return redirect("/dashboard")

# -------- Gemini Init--------------
load_dotenv()
gemini_key = os.getenv("GEMINI_API_KEY")
if gemini_key:
    genai.configure(api_key=gemini_key)
    print("GEMINI KEY LOADED:", gemini_key)
    model = genai.GenerativeModel("gemini-2.5-flash")
else:
    print("GEMINI_API_KEY missing; AI features will fall back to local rules.")
    model = None
# ---------------- AI ----------------
def categorize_expense(text):
    if model is None:
        text_lower = str(text).lower()
        if "food" in text_lower or "restaurant" in text_lower or "cafe" in text_lower:
            return "Food"
        if "travel" in text_lower or "uber" in text_lower or "taxi" in text_lower or "flight" in text_lower:
            return "Travel"
        if "shop" in text_lower or "amazon" in text_lower or "market" in text_lower or "clothes" in text_lower:
            return "Shopping"
        if "bill" in text_lower or "electric" in text_lower or "water" in text_lower or "internet" in text_lower:
            return "Utilities"
        return "Others"

    try:
        prompt = f"""
Categorize this expense into ONLY one word:

Food, Travel, Shopping, Utilities, Others

Expense: {text}

Return ONLY the category name.
"""

        response = model.generate_content(
            prompt,
            generation_config={
                "temperature": 0.5,
                "max_output_tokens": 400
            }
        )
        if not response.text:
            return "Others"

        raw = response.text.strip().lower()

        # STRICT CLEANING
        if "food" in raw:
            return "Food"

        elif "travel" in raw:
            return "Travel"

        elif "shop" in raw:
            return "Shopping"

        elif "util" in raw:
            return "Utilities"

        else:
            return "Others"

    except Exception as e:
        print("Gemini Error:", e)
        return "Others"

def extract_amount(text):

    numbers = re.findall(r"\d+(?:\.\d+)?", text)

    if not numbers:
        return 0

    return max(float(n) for n in numbers)
def lock_previous_months(user_id):

    current_month = datetime.now().strftime("%Y-%m")

    income_docs = db.collection("income") \
        .where("user_id", "==", user_id) \
        .stream()

    for doc in income_docs:

        data = doc.to_dict()

        if data.get("month") != current_month:

            db.collection("income") \
                .document(doc.id) \
                .update({
                    "locked": True
                })
# ---------------- ANALYTICS ----------------
def predict_expenses(monthly):
    if len(monthly) < 2:
        return {}

    months = sorted(monthly.keys())
    values = [monthly[m] for m in months]

    growth = []
    for i in range(1, len(values)):
        if values[i-1] != 0:
            growth.append((values[i]-values[i-1]) / values[i-1])

    avg_growth = sum(growth)/len(growth) if growth else 0

    last = values[-1]
    predictions = {}

    for i in range(1,4):
        last = last * (1 + avg_growth)
        predictions[f"Future-{i}"] = round(last,2)

    return predictions

def detect_anomalies(monthly, category_totals):
    alerts = []

    if len(monthly) < 2:
        return alerts

    avg = sum(monthly.values()) / len(monthly)

    for cat, val in category_totals.items():
        if val > avg * 1.5:
            alerts.append(f"High spending in {cat}: {round(val,2)}")

    return alerts
#---------------- INSIGHTS ----------------
def generate_insights(
    cat_totals,
    income,
    expense,
    monthly_expenses
):

    if model is None:
        return [
            "* 📊 Your overall spending pattern looks stable.",
            "* 💰 Try keeping a consistent monthly savings habit.",
            "* 🏷️ Review high-spend categories before the next cycle.",
            "* 📈 Track recurring bills to improve monthly balance.",
            "* ✅ Maintaining a steady saving routine will improve your profile.",
            "* 🔎 Use monthly reports to spot spending spikes early."
        ]

    try:

        savings = income - expense

        savings_percent = (
            round((savings / income) * 100, 1)
            if income > 0 else 0
        )

        top_category = "None"

        if cat_totals:
            top_category = max(
                cat_totals,
                key=cat_totals.get
            )

        prompt = f"""
You are an advanced AI financial advisor.
User Financial Data:
Income: ₹{income}
Expenses: ₹{expense}
Savings: ₹{savings}
Savings Percentage: {savings_percent}%
Top Spending Category:
{top_category}
Category Breakdown:
{dict(cat_totals)}
Monthly Expenses:
{dict(monthly_expenses)}

Generate EXACTLY 6 insights.

Rules:
- Start every line with *
- Use emojis
- Mention overspending
- Mention savings health
- Mention financial discipline
- Give realistic suggestions
- Keep each point short
- No intro
- No conclusion
"""

        response = model.generate_content(
            prompt
        )

        text = response.text.strip()

        if not text:
            raise Exception(
                "Empty Gemini response"
            )

        # FORMAT INSIGHTS PROPERLY
        lines = text.split("*")
        formatted = []
        for line in lines:
            line = line.strip()
            if line:
                formatted.append(f"* {line}")
        return "\n\n".join(formatted)
    except Exception as e:

        print("Insight Error:", e)

        # SMART LOCAL FALLBACK

        insights = []

        if expense > income:

            insights.append(
                "* 🚨 Your expenses are higher than your income"
            )

        if savings_percent > 40:

            insights.append(
                "* 💰 Excellent savings habit detected"
            )

        elif savings_percent > 20:

            insights.append(
                "* ✅ Your savings pattern looks healthy"
            )

        else:

            insights.append(
                "* ⚠️ Savings percentage is very low"
            )

        if cat_totals:

            top = max(
                cat_totals,
                key=cat_totals.get
            )

            insights.append(
                f"* 📊 Highest spending is on {top}"
            )

        if "Shopping" in cat_totals:

            insights.append(
                "* 🛒 Try reducing shopping expenses"
            )

        if "Food" in cat_totals:

            insights.append(
                "* 🍔 Food spending can be optimized"
            )

        insights.append(
            "* 🎯 Consistent tracking improves financial control"
        )

        return "\n".join(insights[:6])
# ---------------- ALERT SYSTEM ----------------

def generate_alerts(

    user_id,
    income,
    expense,
    category_totals,
    monthly_expenses

):

    try:

        alerts_ref = db.collection("alerts")

        # DELETE OLD UNREAD ALERTS
        old_alerts = alerts_ref \
            .where("user_id", "==", user_id) \
            .where("read", "==", False) \
            .stream()

        for old in old_alerts:
            alerts_ref.document(old.id).delete()

        # ---------------- BASIC LOGIC ALERTS ----------------

        if income > 0:

            expense_ratio = (
                expense / income
            ) * 100

            # WARNING
            if expense_ratio >= 80:

                alerts_ref.add({

                    "user_id": user_id,

                    "type": "warning",

                    "message":
                    f"⚠️ You already used {round(expense_ratio)}% of your income.",

                    "created_at":
                    datetime.now(),

                    "read": False

                })

            # CRITICAL
            if expense > income:

                alerts_ref.add({

                    "user_id": user_id,

                    "type": "critical",

                    "message":
                    "🚨 Expenses exceeded your income this month.",

                    "created_at":
                    datetime.now(),

                    "read": False

                })

        # ---------------- CATEGORY SPIKE ----------------

        if category_totals:

            top_category = max(
                category_totals,
                key=category_totals.get
            )

            top_amount = category_totals[
                top_category
            ]

            if income > 0 and \
               top_amount > income * 0.4:

                alerts_ref.add({

                    "user_id": user_id,

                    "type": "warning",

                    "message":
                    f"📈 High spending detected in {top_category}.",

                    "created_at":
                    datetime.now(),

                    "read": False

                })

        # ---------------- AI ALERTS ----------------

        prompt = f"""
You are an AI financial assistant.

User Data:

Income: ₹{income}

Expenses: ₹{expense}

Category Breakdown:
{dict(category_totals)}

Monthly Expenses:
{dict(monthly_expenses)}

Generate ONLY 2 short financial alerts.

RULES:
- Alert style
- Short
- Useful
- Realistic
- Mention overspending or savings

Example:
⚠️ Food spending increased this month.
🚨 Savings rate is dangerously low.
"""

        response = model.generate_content(
            prompt
        )

        text = response.text.strip()

        lines = text.split("\n")

        for line in lines:

            line = line.strip()

            if line:

                alerts_ref.add({

                    "user_id": user_id,

                    "type": "ai",

                    "message": line,

                    "created_at":
                    datetime.now(),

                    "read": False

                })

    except Exception as e:

        print("Alert Error:", e)
# ---------------- AUTH ----------------
@app.route("/")
def login():
    return render_template("login.html", firebase_config=firebase_web_config())

@app.route("/register")
def register():
    return render_template("register.html", firebase_config=firebase_web_config())

@app.route("/verify_token", methods=["POST"])
def verify_token():
    try:
        data = request.get_json(silent=True) or {}
    except Exception:
        data = {}

    id_token = data.get("token")

    if not id_token:
        return jsonify({"status": "error", "message": "Missing token"}), 400

    try:
        decoded = auth.verify_id_token(id_token)
        session["user_id"] = decoded["uid"]
        session["user_email"] = decoded.get("email", "")
        return jsonify({"status": "success"})
    except Exception as e:
        print("Auth error:", e)
        return jsonify({"status": "error", "message": "Invalid token"}), 401

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ---------------- INCOME ----------------
@app.route("/add_income", methods=["POST"])
def add_income():

    if "user_id" not in session:
        return redirect("/")
    try:
        require_db()
    except RuntimeError:
        return redirect("/")
    user_id = session["user_id"]
    raw = request.form.get("income", "").strip()
    try:
        amount = float(raw)
    except:
        return redirect("/dashboard")
    current_month = datetime.now().strftime("%Y-%m")

    # CHECK IF MONTH ALREADY EXISTS

    income_docs = db.collection("income") \
        .where("user_id", "==", user_id) \
        .where("month", "==", current_month) \
        .stream()

    existing_doc = None

    for doc in income_docs:
        existing_doc = doc
        break

    # UPDATE CURRENT MONTH INCOME
    if existing_doc:
        db.collection("income") \
            .document(existing_doc.id) \
            .update({
                "amount": amount
            })
    else:
        db.collection("income").add({
            "user_id": user_id,
            "month": current_month,
            "amount": amount,
            "locked": False
        })
    return redirect("/dashboard")
# ---------------- DASHBOARD ----------------
@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():

    if "user_id" not in session:
        return redirect("/")
    if db is None:
        demo = demo_dashboard_context(session.get("user_email", ""))
        return render_template(
            "dashboard.html",
            user_email=demo["user_email"],
            pending_transactions=demo["pending_transactions"],
            expenses=demo["expenses"],
            category_totals=demo["category_totals"],
            monthly_expenses=demo["monthly_expenses"],
            monthly_income=demo["monthly_income"],
            forecast=demo["forecast"],
            total_income=demo["total_income"],
            total_expense=demo["total_expense"],
            total_credits=demo["total_credits"],
            balance=demo["balance"],
            savings=demo["savings"],
            insights=demo["insights"],
            alerts=demo["alerts"],
            alerts_data=demo["alerts_data"],
            service_mode=demo["service_mode"],
        )

    user_id = session["user_id"]
    sync_gmail_transactions(user_id)

    # LOCK OLD MONTHS
    lock_previous_months(user_id)

    # ---------------- ADD EXPENSE ----------------
    if request.method == "POST":
        text = request.form.get("expense", "").strip()

        # Prevent empty submissions
        if text:
            category = categorize_expense(text)
            amount = extract_amount(text)
            expense_id = str(uuid.uuid4())
            db.collection("expenses").document(expense_id).set({

                "id": expense_id,
                "user_id": user_id,
                "date": datetime.now().strftime("%Y-%m-%d"),
                "description": text,
                "category": category,
                "amount": float(amount)
            })
        return redirect("/dashboard")
    # ---------------- FETCH EXPENSES ----------------

    expense_docs = (
        db.collection("expenses")
        .where("user_id", "==", user_id)
        .stream()
    )
    rows = []
    for doc in expense_docs:
        data = doc.to_dict()
        rows.append({

            "id": doc.id,
            "date": data.get("date", ""),
            "description": data.get("description", ""),
            "category": data.get("category", "Other"),
            "amount": float(data.get("amount", 0))
        })
    expenses = rows
    # ---------------- ANALYTICS ----------------

    category_totals = defaultdict(float)
    monthly_expenses = defaultdict(float)
    monthly_income = defaultdict(float)
    monthly_expenses = defaultdict(float)
    # EXPENSE ANALYSIS

    current_month = datetime.now().strftime("%Y-%m")

    for r in rows:

        month = r["date"][:7] if r["date"] else "Unknown"

        # STORE MONTHLY HISTORY
        monthly_expenses[month] += r["amount"]

        # CURRENT MONTH ONLY
        if month == current_month:

            category_totals[r["category"]] += r["amount"]

    # ---------------- FETCH MONTHLY INCOME ----------------

    income_docs = (
        db.collection("income")
        .where("user_id", "==", user_id)
        .stream()
    )

    income_rows = []
    for doc in income_docs:
        income_data = doc.to_dict()
        income_rows.append({
            "month": income_data.get("month", "Unknown"),
            "amount": float(income_data.get("amount", 0))
        })
    # MONTHLY INCOME ANALYSIS
    for r in income_rows:

        month = r["month"]

        # STORE EACH MONTH SEPARATELY
        monthly_income[month] = r["amount"]
    # ---------------- FORECAST ----------------
    predictions = predict_expenses(monthly_expenses)
    full_forecast = dict(monthly_expenses)
    full_forecast.update(predictions)

    # ---------------- CURRENT MONTH ----------------

    current = datetime.now().strftime("%Y-%m")

    total_expense = sum(
        amount for month, amount in monthly_expenses.items()
        if month == current
    )
    total_income = sum(
        amount for month, amount in monthly_income.items()
        if month == current
    )
    current_balance = total_income - total_expense
    # ---------------- FETCH CREDITS ----------------

    credit_docs = db.collection("credits") \
        .where("user_id", "==", user_id) \
        .stream()

    total_credits = 0

    for doc in credit_docs:

        credit = doc.to_dict()

        credit_date = credit.get(
            "date",
            ""
        )[:7]

        if credit_date == current:

            total_credits += credit.get(
                "amount",
                0
            )
    # ---------------- SAVINGS ----------------

    savings = max(0, (
        ((current_balance) / total_income) * 100
        if total_income > 0 else 0
    ))

    # ---------------- AI INSIGHTS ----------------

    insights = generate_insights(

        category_totals,
        total_income,
        total_expense,
        monthly_expenses

    )
    generate_alerts(

        user_id,
        total_income,
        total_expense,
        category_totals,
        monthly_expenses
    )
    # ---------------- ALERTS ----------------

    alerts = detect_anomalies(

        monthly_expenses,
        category_totals

    )
    # ---------------- PENDING TRANSACTIONS ----------------

    pending_docs = db.collection(
        "pending_transactions"
    ).where(
        "user_id",
        "==",
        user_id
    ).stream()

    pending_transactions = []

    for doc in pending_docs:

        data = doc.to_dict()

        pending_transactions.append({

            "id": doc.id,

            "date": data.get("date"),

            "description": data.get("description"),

            "amount": data.get("amount"),

            "transaction_type":
            data.get("transaction_type")

        })
    # ---------------- RENDER ----------------
    alert_docs = db.collection("alerts") \
        .where("user_id", "==", user_id) \
        .where("read", "==", False) \
        .stream()
    alerts_data = []
    for doc in alert_docs:
        data = doc.to_dict()
        alerts_data.append({
            "id": doc.id,
            "message":
            data.get("message"),
            "type":
            data.get("type")

        })
    # ---------------- PENDING TRANSACTIONS ----------------

    pending_docs = db.collection(
        "pending_transactions"
    ).where(
        "user_id",
        "==",
        user_id
    ).stream()
    pending_transactions = []
    for doc in pending_docs:
        data = doc.to_dict()
        pending_transactions.append({
            "id": doc.id,
            "date": data.get("date"),
            "description": data.get("description"),
            "amount": data.get("amount"),
            "transaction_type":
            data.get("transaction_type")
        })
    # ---------------- FETCH CREDITS ----------------

    credit_docs = db.collection("credits") \
        .where("user_id", "==", user_id) \
        .stream()

    total_credits = 0

    for doc in credit_docs:

        credit = doc.to_dict()

        credit_date = credit.get(
            "date",
            ""
        )[:7]

        if credit_date == current:

            total_credits += credit.get(
                "amount",
                0
            )
    return render_template(
        "dashboard.html",
        user_email=session.get("user_email"),
        pending_transactions=pending_transactions,
        expenses=expenses,
        category_totals=dict(category_totals),
        monthly_expenses=dict(monthly_expenses),
        monthly_income=dict(monthly_income),
        forecast=full_forecast,
        total_income=total_income,
        total_expense=total_expense,
        total_credits=total_credits,
        balance=current_balance,
        savings=round(savings, 1),
        insights=insights,
        alerts=alerts,
        alerts_data=alerts_data
    )
# ================= NEW PAGES =================
@app.route("/verify_transaction/<txn_id>")
def verify_transaction(txn_id):

    if "user_id" not in session:
        return redirect("/")
    if db is None:
        return redirect("/dashboard")

    txn_ref = db.collection(
        "pending_transactions"
    ).document(txn_id)

    txn_doc = txn_ref.get()

    if not txn_doc.exists:
        return redirect("/dashboard")

    txn = txn_doc.to_dict()

    transaction_type = txn.get(
        "transaction_type"
    )

    amount = txn.get("amount")

    # ---------------- DEBIT = EXPENSE ----------------

    if transaction_type == "debit":

        expense_id = str(uuid.uuid4())

        db.collection("expenses") \
            .document(expense_id) \
            .set({

                "id": expense_id,
                "user_id": txn["user_id"],
                "date": txn["date"],
                "description": "Bank Debit",
                "category": "Utilities",
                "amount": amount
            })

    # ---------------- CREDIT = BALANCE ONLY ----------------

    elif transaction_type == "credit":

        credit_id = str(uuid.uuid4())

        db.collection("credits") \
            .document(credit_id) \
            .set({

                "id": credit_id,
                "user_id": txn["user_id"],
                "date": txn["date"],
                "amount": amount
            })

    txn_ref.delete()

    return redirect("/dashboard")


@app.route("/reject_transaction/<txn_id>", methods=["POST", "GET"])
def reject_transaction(txn_id):

    if "user_id" not in session:
        return redirect("/")
    if db is None:
        return redirect("/dashboard")

    db.collection("pending_transactions").document(txn_id).delete()
    return redirect("/dashboard")
#------transaction route----------
@app.route("/transactions")
def transactions():
    if "user_id" not in session:
        return redirect("/")
    if db is None:
        return render_template(
            "transactions.html",
            monthly_transactions={
                datetime.now().strftime("%Y-%m"): [
                    {"date": datetime.now().strftime("%Y-%m-%d"), "description": "Demo transaction", "category": "Food", "amount": 850.0}
                ]
            }
        )
    expense_docs = db.collection("expenses") \
        .where("user_id", "==", session["user_id"]) \
        .stream()
    monthly_transactions = defaultdict(list)
    for doc in expense_docs:
        data = doc.to_dict()
        date = data.get("date", "")
        month = date[:7]
        monthly_transactions[month].append({
            "id": doc.id,
            "date": date,
            "description": data.get("description"),
            "category": data.get("category"),
            "amount": data.get("amount")
        })
    sorted_transactions = dict(

        sorted(
            monthly_transactions.items(),
            reverse=True
        )
    )
    return render_template(
        "transactions.html",
        monthly_transactions=sorted_transactions
    )
#---------reports-------------
@app.route("/reports")
def reports():

    if "user_id" not in session:
        return redirect("/")
    if db is None:
        return render_template(
            "reports.html",
            total_income=42000.0,
            total_expense=2780.0,
            savings=39220.0,
            savings_percent=93.3,
            health_score="Excellent 🚀",
            top_categories=[("Food", 850.0), ("Utilities", 1250.0), ("Travel", 680.0)],
            category_totals={"Food": 850.0, "Utilities": 1250.0, "Travel": 680.0},
            monthly_expenses={datetime.now().strftime("%Y-%m"): 2780.0},
            monthly_income={datetime.now().strftime("%Y-%m"): 42000.0},
            insights=["💰 Strong savings habit", "📊 Spending is in a healthy range"]
        )
    user_id = session["user_id"]
    # ---------------- FETCH EXPENSES ----------------
    expense_docs = db.collection("expenses") \
        .where("user_id", "==", user_id) \
        .stream()

    expense_rows = []
    for doc in expense_docs:
        data = doc.to_dict()
        expense_rows.append({
            "date": data.get("date"),
            "category": data.get("category"),
            "amount": data.get("amount", 0)
        })
    # ---------------- FETCH INCOME ----------------
    income_docs = db.collection("income") \
        .where("user_id", "==", user_id) \
        .stream()

    income_rows = []

    for doc in income_docs:
        income_data = doc.to_dict()
        income_rows.append({
            "date": income_data.get("month"),
            "amount": income_data.get("amount", 0)
        })
    # ---------------- CALCULATIONS ----------------
    total_expense = 0
    total_income = 0
    monthly_income = defaultdict(float)
    category_totals = defaultdict(float)
    monthly_expenses = defaultdict(float)

    highest_expense = 0
    highest_category = "None"
    # ---------------- EXPENSE ANALYSIS ----------------
    for row in expense_rows:

        date = row.get("date") or ""
        category = row.get("category") or "Other"
        amount = float(row.get("amount", 0) or 0)
        total_expense += amount
        category_totals[category] += amount
        month = date[:7] if date else "Unknown"
        monthly_expenses[month] += amount
        # HIGHEST CATEGORY
        if category_totals[category] > highest_expense:
            highest_expense = category_totals[category]
            highest_category = category
    # ---------------- INCOME ----------------
    for row in income_rows:

        month = str(row.get("date") or "Unknown")
        amount = float(row.get("amount", 0) or 0)

        total_income += amount

        # STORE MONTHLY INCOME
        monthly_income[month] = amount
    # ---------------- SAVINGS ----------------
    savings = total_income - total_expense

    savings_percent = (
        round((savings / total_income) * 100, 1)
        if total_income > 0 else 0
    )
    # ---------------- HEALTH SCORE ----------------
    if savings_percent >= 50:

        health_score = "Excellent 🚀"

    elif savings_percent >= 30:

        health_score = "Good ✅"

    elif savings_percent >= 10:

        health_score = "Average ⚠️"

    else:

        health_score = "Critical 🚨"

    # ---------------- SMART INSIGHTS ----------------

    insights = []

    if total_expense > total_income:

        insights.append(
            "⚠️ Expenses exceeded income"
        )

    if savings_percent > 40:

        insights.append(
            "💰 Strong savings habit"
        )

    if highest_category != "None":

        insights.append(
            f"📊 Highest spending category: {highest_category}"
        )
    if len(monthly_expenses) >= 2:

        months = list(monthly_expenses.values())

        if months[-1] > months[-2]:

            insights.append(
                "📈 Spending increased recently"
            )
        else:
            insights.append(
                "📉 Spending decreased recently"
            )
    # ---------------- TOP CATEGORIES ----------------
    top_categories = sorted(
        category_totals.items(),
        key=lambda x: x[1],
        reverse=True
    )[:3]

    ordered_monthly_expenses = dict(sorted(monthly_expenses.items()))
    ordered_monthly_income = dict(sorted(monthly_income.items()))

    # ---------------- RENDER ----------------
    print("category_totals:", dict(category_totals))
    print("monthly_expenses:", ordered_monthly_expenses)
    print("monthly_income:", ordered_monthly_income)
    print(type(monthly_income))
    return render_template(
        "reports.html",
        total_income=round(total_income, 2),
        total_expense=round(total_expense, 2),
        savings=round(savings, 2),
        savings_percent=savings_percent,
        health_score=health_score,
        top_categories=top_categories,
        category_totals=dict(category_totals),
        monthly_expenses=ordered_monthly_expenses,
        monthly_income=ordered_monthly_income,
        insights=insights
    )
def generate_goal_plan(
    goal_name,
    target_amount,
    monthly_income,
    monthly_expense,
    existing_goals
):

    prompt = f"""
You are an AI Financial Planner.

Analyze user's monthly financial behavior.

MONTHLY INCOME:
{monthly_income}

MONTHLY EXPENSES:
{monthly_expense}

EXISTING GOALS:
{existing_goals}

NEW GOAL:
{goal_name}

TARGET:
₹{target_amount}

TASK:

Suggest:
1. Safe monthly saving amount
2. Goal completion timeline in months

RULES:
- Consider existing goals
- Consider user's saving behavior
- Avoid unrealistic plans

RETURN ONLY:

Monthly Saving: 5000
Timeline: 10
"""

    try:

        response = model.generate_content(prompt)

        text = response.text.strip()

        saving_match = re.search(
            r"Monthly Saving:\s*(\d+)",
            text
        )

        timeline_match = re.search(
            r"Timeline:\s*(\d+)",
            text
        )

        monthly_saving = (
            float(saving_match.group(1))
            if saving_match else 1000
        )

        timeline = (
            int(timeline_match.group(1))
            if timeline_match else 12
        )

        return monthly_saving, timeline

    except Exception as e:

        print("Goal AI Error:", e)

        return 1000, 12
# --------- GOALS ---------------------------
# ---------------- SMART BUDGET ----------------
def calculate_goal_facts(income, expense, target, current):
    monthly_surplus = max(float(income) - float(expense), 0)
    remaining_goal = max(float(target) - float(current), 0)
    return {
        "monthly_income": round(float(income), 2),
        "monthly_expenses": round(float(expense), 2),
        "monthly_surplus": round(monthly_surplus, 2),
        "target_amount": round(float(target), 2),
        "current_amount": round(float(current), 2),
        "remaining_goal": round(remaining_goal, 2),
        "maximum_possible": round(min(monthly_surplus, remaining_goal), 2),
    }


def recommend_goal_saving(income, expense, target, current):
    facts = calculate_goal_facts(income, expense, target, current)
    maximum = facts["maximum_possible"]
    fallback = round(min(maximum, facts["monthly_surplus"] * 0.7), 2)

    if maximum <= 0 or model is None:
        return fallback

    prompt = f"""
You are FinGuru's financial planning engine. Use the supplied financial facts exactly.
Do not invent or change any supplied number.

FINANCIAL FACTS
{json.dumps(facts)}

Recommend a sustainable monthly contribution and preserve a reasonable emergency buffer.
Never recommend more than maximum_possible or less than zero.

Return ONLY valid JSON:
{{
  "recommended_monthly_saving": number,
  "months_to_goal": number,
  "goal_feasible": true,
  "reason": "short explanation"
}}
"""

    try:
        response = model.generate_content(
            prompt,
            generation_config={"temperature": 0.2, "max_output_tokens": 300}
        )
        raw = str(getattr(response, "text", "")).strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
        json_start = raw.find("{")
        json_end = raw.rfind("}")
        if json_start >= 0 and json_end > json_start:
            raw = raw[json_start:json_end + 1]
        recommendation = json.loads(raw)
        amount = float(recommendation["recommended_monthly_saving"])
        if not math.isfinite(amount):
            raise ValueError("Recommendation is not finite")
        return round(max(0, min(amount, maximum)), 2)
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as e:
        print("Goal AI validation error:", e)
        return fallback
    except Exception as e:
        print("Goal AI Error:", e)
        return fallback


def smart_monthly_budget(

    user_id,
    current_income,
    current_expense

):

    return round(max(current_income - current_expense, 0) * 0.7, 2)

    try:

        # ---------------- GET PREVIOUS MONTH ----------------

        months = []

        income_docs = db.collection("income") \
            .where("user_id", "==", user_id) \
            .stream()

        income_data = []

        for doc in income_docs:

            data = doc.to_dict()

            income_data.append({

                "month": data.get("month"),

                "amount": data.get("amount", 0)

            })
        income_data = sorted(
            income_data,
            key=lambda x: datetime.strptime(
                x["month"],
                "%Y-%m"
            )
        )
        previous_income = None
        previous_expense = None
        # ---------------- PREVIOUS MONTH ----------------

        if len(income_data) >= 2:

            previous_month = income_data[-2]["month"]

            previous_income = income_data[-2]["amount"]

            expense_docs = db.collection("expenses") \
                .where("user_id", "==", user_id) \
                .stream()

            total_prev_expense = 0

            for doc in expense_docs:

                expense = doc.to_dict()

                date = expense.get(
                    "date",
                    ""
                )[:7]

                if date == previous_month:

                    total_prev_expense += expense.get(
                        "amount",
                        0
                    )

            previous_expense = total_prev_expense

        # ---------------- FIRST MONTH USER ----------------

        else:

            previous_income = current_income

            previous_expense = current_expense

        # ---------------- BALANCE ----------------

        remaining = max(
            previous_income - previous_expense,
            0
        )

        # ---------------- AI PROMPT ----------------

        prompt = f"""
You are an intelligent financial advisor.

User Financial Behavior:

Previous Month Income:
₹{previous_income}

Previous Month Expenses:
₹{previous_expense}

Remaining Balance:
₹{remaining}

TASK:

Suggest a SAFE monthly saving amount.

RULES:
- Keep recommendation realistic
- Do not recommend aggressive savings
- Consider spending behavior
- Return ONLY number

Example:
2500
"""

        response = model.generate_content(
            prompt
        )

        text = response.text.strip()

        amount_match = re.search(
            r"\d+",
            text
        )

        if amount_match:

            return float(
                amount_match.group()
            )

        return round(remaining * 0.3, 2)

    except Exception as e:

        print("AI Saving Error:", e)

        remaining = max(
            current_income - current_expense,
            0
        )

        return round(
            remaining * 0.3,
            2
        )

@app.route("/goals", methods=["GET", "POST"])
def goals():

    if "user_id" not in session:
        return redirect("/")
    if db is None:
        return render_template(
            "goals.html",
            goals=[{
                "id": "demo-goal",
                "goal_name": "Emergency Fund",
                "target": 20000,
                "current": 6000,
                "monthly": 2500,
                "remaining": 14000,
                "months": 6,
                "progress": 30.0,
                "suggested": 2500,
                "actual_monthly": 2500,
                "saving_type": "suggested",
                "status": "Getting Started ⚡"
            }],
            smart_monthly_saving=2500,
            service_mode="demo"
        )

    user_id = session["user_id"]
    monthly_expense = defaultdict(float)
    monthly_income = defaultdict(float)
    # ---------------- FETCH MONTHLY INCOME ----------------
    income_docs = db.collection("income") \
        .where("user_id", "==", user_id) \
        .stream()
    total_income = 0
    for doc in income_docs:

        income_data = doc.to_dict()
        amount = income_data.get("amount", 0)
        month = income_data.get("month")
        total_income += amount

        monthly_income[month] += amount
    # ---------------- FETCH EXPENSES ----------------

    expense_docs = db.collection("expenses") \
        .where("user_id", "==", user_id) \
        .stream()

    total_expense = 0

    for doc in expense_docs:

        expense = doc.to_dict()

        total_expense += expense.get("amount", 0)
        expense_month = expense.get("date", "")[:7]
        monthly_expense[expense_month] += expense.get("amount", 0)
    # ---------------- ADD GOAL ----------------

    if request.method == "POST":

        goal_name = request.form.get("goal_name")

        target_amount = float(
            request.form.get("target_amount", 0)
        )
        current_amount = float(
            request.form.get("current_amount", 0)
        )
        saving_type = request.form.get("saving_type", "suggested")
        monthly_input = request.form.get(
            "monthly_saving",
            ""
        ).strip()

        try:
            custom_monthly = float(monthly_input)
        except:
            custom_monthly = 0

        if target_amount <= 0 or current_amount < 0:
            return redirect("/goals")

        suggested_monthly = recommend_goal_saving(
            total_income,
            total_expense,
            target_amount,
            current_amount
        )

        if saving_type == "custom" and custom_monthly > 0:
            monthly_saving = min(
                custom_monthly,
                max(total_income - total_expense, 0),
                max(target_amount - current_amount, 0)
            )
        else:
            monthly_saving = suggested_monthly

        goal_id = str(uuid.uuid4())
        remaining_amount = max(
            target_amount - current_amount,
            0
        )

        timeline_months = (
            math.ceil(
                remaining_amount / monthly_saving
            )
            if monthly_saving > 0 else 0
        )
        db.collection("goals").document(goal_id).set({
            "user_id": user_id,
            "goal_name": goal_name,
            "target_amount": target_amount,
            "current_amount": current_amount,
            "monthly_saving": monthly_saving,
            "timeline_months": timeline_months,
            "saving_type": saving_type,
            "created_at": datetime.now().strftime("%Y-%m-%d")
        })
        return redirect("/goals")
    # ---------------- FETCH GOALS ----------------

    goal_docs = db.collection("goals") \
        .where("user_id", "==", user_id) \
        .stream()

    goals_data = []

    for doc in goal_docs:

        goal = doc.to_dict()
        target = goal.get("target_amount", 0)
        current = goal.get("current_amount", 0)
        monthly = goal.get("monthly_saving", 0)
        remaining = max(target - current, 0)
        progress = round(
            (current / target) * 100,
            1
        ) if target > 0 else 0
        progress = min(progress, 100)

        months = goal.get("timeline_months", 0)

        if progress >= 100:
            status = "Goal Completed"

        elif progress >= 80:
            status = "Almost There 🚀"

        elif progress >= 50:
            status = "On Track ✅"

        else:
            status = "Getting Started ⚡"

        goals_data.append({
            "id": doc.id,
            "goal_name": goal.get("goal_name"),
            "target": target,
            "current": current,
            "monthly": monthly,
            "remaining": remaining,
            "months": months,
            "progress": progress,
            "suggested": recommend_goal_saving(
                total_income,
                total_expense,
                target,
                current
            ),
            "actual_monthly": monthly,
            "saving_type": goal.get("saving_type"),
            "status": status
        })
    return render_template(

        "goals.html",

        goals=goals_data,

        smart_monthly_saving = smart_monthly_budget(
            user_id,
            total_income,
            total_expense
        )
    )
#--------delete goal----------------
@app.route('/delete_goal/<goal_id>', methods=['POST'])
def delete_goal(goal_id):

    if "user_id" not in session:
        return redirect("/")

    db.collection("goals").document(goal_id).delete()

    return redirect('/goals')
#---------------- update goal ----------------
@app.route(
    '/update_monthly/<goal_id>',
    methods=['POST']
)
def update_monthly(goal_id):
    if "user_id" not in session:
        return redirect("/")
    raw_amount = request.form.get(
        "monthly_saving",
        ""
    ).strip()
    try:
        new_amount = float(raw_amount)
    except:
        return redirect('/goals')
    if new_amount <= 0:
        return redirect('/goals')
    goal_ref = db.collection("goals") \
        .document(goal_id)
    goal_data = goal_ref.get()
    if not goal_data.exists:
        return redirect('/goals')
    goal = goal_data.to_dict()
    target = goal.get(
        "target_amount",
        0
    )
    current = goal.get(
        "current_amount",
        0
    )
    remaining = max(
        target - current,
        0
    )
    income_docs = db.collection("income") \
        .where("user_id", "==", session["user_id"]) \
        .stream()
    total_income = sum(doc.to_dict().get("amount", 0) for doc in income_docs)
    expense_docs = db.collection("expenses") \
        .where("user_id", "==", session["user_id"]) \
        .stream()
    total_expense = sum(doc.to_dict().get("amount", 0) for doc in expense_docs)
    new_amount = min(
        new_amount,
        max(total_income - total_expense, 0),
        remaining
    )
    timeline = math.ceil(
        remaining / new_amount
    ) if new_amount > 0 else 0
    goal_ref.update({
        "monthly_saving": new_amount,
        "timeline_months": timeline
    })
    return redirect('/goals')
#=========distribute savings=================
@app.route('/distribute_savings', methods=['POST'])
def distribute_savings():
    if "user_id" not in session:
        return redirect("/")
    user_id = session["user_id"]
    # ---------------- GET INCOME ----------------

    current_month = datetime.now().strftime("%Y-%m")

    income_docs = db.collection("income") \
        .where("user_id", "==", user_id) \
        .where("month", "==", current_month) \
        .stream()
    total_income = 0
    income_doc_id = None
    for doc in income_docs:
        income_data = doc.to_dict()
        total_income += income_data.get("amount", 0)
        income_doc_id = doc.id
    # ---------------- GET EXPENSES ----------------

    expense_docs = db.collection("expenses") \
        .where("user_id", "==", user_id) \
        .stream()

    total_expense = 0

    for doc in expense_docs:

        expense = doc.to_dict()

        total_expense += expense.get("amount", 0)

    # ---------------- CALCULATE REMAINING ----------------

    remaining = total_income - total_expense

    if remaining <= 0:
        return redirect('/goals')

    # ---------------- FETCH GOALS ----------------

    goal_docs = db.collection("goals") \
        .where("user_id", "==", user_id) \
        .stream()

    used_amount = 0

    # ---------------- DISTRIBUTE MONEY ----------------

    for doc in goal_docs:

        goal = doc.to_dict()

        goal_id = doc.id

        current_amount = goal.get("current_amount", 0)

        target_amount = goal.get("target_amount", 0)

        monthly_saving = goal.get(
            "monthly_saving",
            0
        )

        needed = target_amount - current_amount

        if needed <= 0:
            continue

        add_amount = min(
            monthly_saving,
            remaining,
            needed
        )

        # UPDATE GOAL

        db.collection("goals") \
            .document(goal_id) \
            .update({
                "current_amount":
                current_amount + add_amount

            })
        # ADD GOAL SAVING AS EXPENSE TRANSACTION

        expense_id = str(uuid.uuid4())

        db.collection("expenses").document(expense_id).set({

            "id": expense_id,
            "user_id": user_id,
            "date": datetime.now().strftime("%Y-%m-%d"),
            "description": f"Goal Saving - {goal.get('goal_name')}",
            "category": "Goals",
            "amount": float(add_amount)

        })
        remaining -= add_amount

        used_amount += add_amount

        if remaining <= 0:
            break  
    return redirect('/goals')     
#-----upload receipt------------
@app.route('/upload_receipt')
def upload_receipt():
    return render_template('upload_receipt.html')
#----------------scan receipt----------------
@app.route('/scan_receipt', methods=['POST'])
def scan_receipt():

    if "user_id" not in session:
        return redirect("/")

    file = request.files.get('receipt')

    if not file or file.filename == "":
        return "Upload Failed"

    try:
        image = Image.open(file)
    except Exception as e:
        print("Image Error:", e)
        return "Invalid Image"

    # IMAGE PREPROCESSING
    image = image.convert('L')
    width, height = image.size

    image = image.resize(
        (width * 3, height * 3)
    )

    image = image.point(
        lambda x: 0 if x < 150 else 255
    )

    custom_config = r'--oem 3 --psm 11'

    text = pytesseract.image_to_string(
        image,
        config=custom_config
    )

    print("OCR TEXT:")
    print(text)

    lines = [
        line.strip()
        for line in text.split('\n')
        if line.strip()
    ]

    shop = "Receipt Expense"

    for line in lines:
        if not any(word in line.lower() for word in [
            "tax",
            "invoice",
            "qty",
            "price",
            "total",
            "cash",
            "bill"
        ]) and len(line) > 3:
            shop = line
            break

    amount = 0
    patterns = [
        r'total\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',
        r'grand total\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',
        r'amount\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',
        r'net amount\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)'
    ]

    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            amount = match.group(1)
            break

    if amount == 0:
        numbers = re.findall(r'\d+(?:\.\d{1,2})?', text)
        valid_numbers = []
        for n in numbers:
            try:
                num = float(n)
                if num > 20:
                    valid_numbers.append(num)
            except:
                pass
        if valid_numbers:
            amount = max(valid_numbers)

    try:
        amount = float(amount)
    except:
        amount = 0

    if amount <= 0:
        return "Unable to read receipt amount"

    cleaned_text = f"""
    Shop: {shop}

    Receipt:
    {text}
    """

    category = categorize_expense(cleaned_text)

    print("Shop:", shop)
    print("Amount:", amount)
    print("Category:", category)

    expense_id = str(uuid.uuid4())

    db.collection("expenses").document(expense_id).set({
        "id": expense_id,
        "user_id": session["user_id"],
        "date": datetime.now().strftime("%Y-%m-%d"),
        "description": shop,
        "category": category,
        "amount": amount
    })
    return redirect('/dashboard')
# ---------------- DELETE EXPENSE ----------------
@app.route('/delete_expense/<expense_id>', methods=['POST'])
def delete_expense(expense_id):

    if "user_id" not in session:
        return jsonify({"status": "error"})

    if db is None:
        return jsonify({"status": "success"})

    try:

        db.collection("expenses") \
            .document(expense_id) \
            .delete()

        return jsonify({"status": "success"})

    except Exception as e:

        print("Delete Error:", e)

        return jsonify({"status": "error"})
# ---------------- CHAT ----------------
@app.route("/chat", methods=["POST"])
def chat():
    if "user_id" not in session:
        return jsonify({"reply":"Unauthorized"})

    payload = request.get_json(silent=True) or {}
    msg = str(payload.get("message", "")).strip()

    if not msg:
        return jsonify({"reply": "Please ask a financial question."})

    if model is None:
        lower_msg = msg.lower()
        if "spend" in lower_msg or "expense" in lower_msg or "budget" in lower_msg:
            reply = "Your spending should stay under control if you keep recurring costs in check and review category trends each month."
        elif "save" in lower_msg or "goal" in lower_msg:
            reply = "A steady monthly savings habit is usually the safest approach. Try to automate a fixed contribution toward your goal."
        else:
            reply = "I’m running in demo mode right now, so I can give general financial guidance while your AI service is unavailable."
        return jsonify({"reply": reply})

    try:
        response = model.generate_content(
            msg,
            generation_config={
                "temperature": 0.7,
                "max_output_tokens": 300
            }
        )
        reply = response.text.strip()
    except Exception:
        reply = "I’m unable to respond right now, but your spending habits are more important than one-off totals. Try reviewing your monthly summaries."

    return jsonify({"reply": reply})
# ==============================
# AUTO GMAIL TRANSACTION SYNC
# ==============================

def sync_gmail_transactions(user_id):

    if "gmail_credentials" not in session:
        return
    if db is None:
        return

    try:

        creds = Credentials(
            **session["gmail_credentials"]
        )

        service = build(
            'gmail',
            'v1',
            credentials=creds
        )

        # SEARCH TRANSACTION EMAILS

        results = service.users().messages().list(

            userId='me',

            q='credited OR debited OR sent OR received OR transaction',

            maxResults=100

        ).execute()

        messages = results.get('messages', [])

        for msg in messages:

            txt = service.users().messages().get(

                userId='me',

                id=msg['id']

            ).execute()

            payload = txt['payload']

            parts = payload.get("parts")

            data = ""

            if parts:

                for part in parts:

                    if part['mimeType'] == 'text/plain':

                        data = part['body'].get('data')

                        break

            else:

                data = payload['body'].get('data')

            if not data:
                continue

            try:

                decoded_bytes = base64.urlsafe_b64decode(data + "==")
                html = decoded_bytes.decode("utf-8", errors="ignore")

            except:
                continue

            soup = BeautifulSoup(
                html,
                "html.parser"
            )

            text = soup.get_text()

            lower = text.lower()

            # =========================
            # DETECT AMOUNT
            # =========================

            amount_match = re.search(

                r'(?:₹|Rs\.?|INR)\s?([\d,]+(?:\.\d+)?)',

                text

            )

            if not amount_match:
                continue

            amount = float(
                amount_match.group(1).replace(",", "")
            )

            # =========================
            # DETECT TYPE
            # =========================

            transaction_type = None

            if "credited" in lower or \
               "received" in lower:

                transaction_type = "credit"

            elif "debited" in lower or \
                 "spent" in lower or \
                 "paid" in lower:

                transaction_type = "debit"

            if not transaction_type:
                continue

            # =========================
            # PREVENT DUPLICATES
            # =========================

            duplicate = False

            # CHECK EXPENSES
            expense_check = db.collection("expenses") \
                .where("user_id", "==", user_id) \
                .where("amount", "==", amount) \
                .stream()

            for _ in expense_check:
                duplicate = True
                break

            # CHECK CREDITS
            credit_check = db.collection("credits") \
                .where("user_id", "==", user_id) \
                .where("amount", "==", amount) \
                .stream()

            for _ in credit_check:
                duplicate = True
                break

            if duplicate:
                continue
            # =========================
            # SAVE TO VERIFICATION TABLE
            # =========================
            existing_pending = db.collection("pending_transactions") \
                .where("user_id", "==", user_id) \
                .where("amount", "==", amount) \
                .stream()
            already_exists = False
            for _ in existing_pending:
                already_exists = True
                break
            if already_exists:
                continue
            pending_id = str(uuid.uuid4())
            db.collection("pending_transactions") \
                .document(pending_id) \
                .set({
                    "id": pending_id,
                    "user_id": user_id,
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "description": "Gmail Auto Sync",
                    "amount": amount,
                    "transaction_type": transaction_type,
                    "verified": False
                })
            print(
                "PENDING TRANSACTION:",
                transaction_type,
                amount
            )
    except Exception as e:
        print("GMAIL SYNC ERROR:", e)
# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)