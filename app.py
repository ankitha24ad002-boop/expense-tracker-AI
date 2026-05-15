print("RUNNING CORRECT APP.PY FILE")
from flask import Flask, render_template, request, redirect, session, jsonify
import sqlite3
import os
from PIL import Image
import pytesseract
import re
from datetime import datetime
from collections import defaultdict
print("RUNNING FILE:", os.path.abspath(__file__))
# GROQ
from groq import Groq

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# FIREBASE ADMIN
import firebase_admin
from firebase_admin import credentials, auth
# ---------------- INIT ----------------
app = Flask(__name__)
app.secret_key = "supersecretkey"

# 🔐 Firebase Admin Init
cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred)

# 🤖 Groq Init
from dotenv import load_dotenv
import os
load_dotenv()
groq_key = os.getenv("GROQ_API_KEY")
client = Groq(api_key=groq_key)
# ---------------- DATABASE ----------------
def init_db():
    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    c.execute("""
    CREATE TABLE IF NOT EXISTS expenses (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT,
        date TEXT,
        description TEXT,
        category TEXT,
        amount REAL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS income (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT,
        date TEXT,
        amount REAL
    )
    """)
    c.execute("""
    CREATE TABLE IF NOT EXISTS goals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id TEXT,
        goal_name TEXT,
        target_amount REAL,
        current_amount REAL,
        monthly_saving REAL,
        created_at TEXT
    )
    """)

    conn.commit()
    conn.close()

init_db()

# ---------------- AI ----------------
def categorize_expense(text):
    try:
        res = client.chat.completions.create(
            messages=[{
                "role": "user",
                "content": f"""
Categorize this expense into ONLY one word:
Food, Travel, Shopping, Utilities, Others

Expense: {text}

Return ONLY the category name. No explanation.
"""
            }],
            model="llama-3.1-8b-instant",
            temperature=0
        )

        raw = res.choices[0].message.content.strip().lower()

        # ✅ STRICT CLEANING (VERY IMPORTANT)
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

    except:
        return "Others"

def extract_amount(text):
    match = re.search(r"\d+(\.\d+)?", text)
    return float(match.group()) if match else 0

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

def generate_insights(cat_totals, income, expense, monthly_expenses):
    try:
        prompt = f"""
Income: {income}
Expense: {expense}
Monthly Expenses: {monthly_expenses}
Category: {cat_totals}

Give exactly 4 short financial insights.
Rules:
- Each line must start with "*"
- Include an emoji
- Keep it short (1 line)
- No extra text
"""

        res = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[
                {"role": "user", "content": prompt}
            ]
        )

        return res.choices[0].message.content.strip()

    except Exception as e:
        print("Error:", e)
        return "* ⚠️ No insights available\n* 💡 Add more data\n* 📊 Track expenses\n* 💰 Save regularly"
# ---------------- AUTH ----------------
@app.route("/")
def login():
    return render_template("login.html")

@app.route("/register")
def register():
    return render_template("register.html")

@app.route("/verify_token", methods=["POST"])
def verify_token():
    data = request.get_json()
    id_token = data.get("token")

    try:
        decoded = auth.verify_id_token(id_token)
        session["user_id"] = decoded["uid"]
        return jsonify({"status": "success"})
    except Exception as e:
        print("Auth error:", e)
        return jsonify({"status": "error"}), 401

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ---------------- INCOME ----------------
@app.route("/add_income", methods=["POST"])
def add_income():

    if "user_id" not in session:
        return redirect("/")

    raw = request.form.get("income", "").strip()

    try:
        amount = float(raw)
    except:
        return redirect("/dashboard")

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    # REMOVE previous income
    c.execute(
        "DELETE FROM income WHERE user_id=?",
        (session["user_id"],)
    )

    # ADD new income
    c.execute(
        "INSERT INTO income (user_id,date,amount) VALUES (?,?,?)",
        (
            session["user_id"],
            datetime.now().strftime("%Y-%m-%d"),
            amount
        )
    )

    conn.commit()
    conn.close()

    return redirect("/dashboard")

# ---------------- DASHBOARD ----------------
@app.route("/dashboard", methods=["GET","POST"])
def dashboard():

    if "user_id" not in session:
        return redirect("/")

    user_id = session["user_id"]

    if request.method == "POST":
        text = request.form.get("expense","")

        category = categorize_expense(text)
        amount = extract_amount(text)

        conn = sqlite3.connect("database.db")
        c = conn.cursor()
        c.execute("""
        INSERT INTO expenses (user_id,date,description,category,amount)
        VALUES (?,?,?,?,?)
        """, (user_id, datetime.now().strftime("%Y-%m-%d"), text, category, amount))
        conn.commit()
        conn.close()

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    c.execute("SELECT id,date,description,category,amount FROM expenses WHERE user_id=?", (user_id,))
    rows = c.fetchall()

    c.execute("SELECT date,amount FROM income WHERE user_id=?", (user_id,))
    income_rows = c.fetchall()

    conn.close()

    expenses = [
    {
        "id": r[0],
        "date": r[1],
        "description": r[2],
        "category": r[3],
        "amount": r[4]
    }
    for r in rows
]

    category_totals = defaultdict(float)
    monthly_expenses = defaultdict(float)
    monthly_income = defaultdict(float)

    for r in rows:
        m = r[1][:7] if r[1] else "Unknown"
        category_totals[r[3]] += r[4]   # ✅ category & amount
        monthly_expenses[m] += r[4]

    for r in income_rows:
        m = r[0][:7]
        monthly_income[m] += r[1]

    predictions = predict_expenses(monthly_expenses)
    full_forecast = dict(monthly_expenses)
    full_forecast.update(predictions)

    current = datetime.now().strftime("%Y-%m")

    total_expense = monthly_expenses.get(current, 0)
    total_income = monthly_income.get(current, 0)

    savings = round(((total_income-total_expense)/total_income*100),1) if total_income > 0 else 0
    insights = generate_insights(category_totals, total_income, total_expense, monthly_expenses)
    alerts = detect_anomalies(monthly_expenses, category_totals)

    return render_template("dashboard.html",
        expenses=expenses,
        category_totals=dict(category_totals),
        monthly_expenses=dict(monthly_expenses),
        monthly_income=dict(monthly_income),
        forecast=full_forecast,
        total_income=total_income,
        total_expense=total_expense,
        savings=round(savings,1),
        insights=insights,
        alerts=alerts
    )
# ================= NEW PAGES =================

@app.route("/transactions")
def transactions():

    if "user_id" not in session:
        return redirect("/")

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    c.execute("""
    SELECT id,date,description,category,amount
    FROM expenses
    WHERE user_id=?
    ORDER BY date DESC
    """, (session["user_id"],))

    rows = c.fetchall()
    conn.close()

    expenses = [{
        "id": r[0],
        "date": r[1],
        "description": r[2],
        "category": r[3],
        "amount": r[4]
    } for r in rows]

    return render_template("transactions.html", expenses=expenses)

#---------reports-------------
@app.route("/reports")
def reports():

    if "user_id" not in session:
        return redirect("/")

    user_id = session["user_id"]

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    # ---------------- EXPENSES ----------------
    c.execute("""
    SELECT date, category, amount
    FROM expenses
    WHERE user_id=?
    ORDER BY date ASC
    """, (user_id,))

    expense_rows = c.fetchall()

    # ---------------- INCOME ----------------
    c.execute("""
    SELECT date, amount
    FROM income
    WHERE user_id=?
    ORDER BY date ASC
    """, (user_id,))

    income_rows = c.fetchall()

    conn.close()

    # ---------------- CALCULATIONS ----------------
    total_expense = 0
    total_income = 0

    category_totals = defaultdict(float)
    monthly_expenses = defaultdict(float)

    highest_expense = 0
    highest_category = "None"

    for row in expense_rows:

        date = row[0]
        category = row[1]
        amount = row[2]

        total_expense += amount
        category_totals[category] += amount

        month = date[:7]
        monthly_expenses[month] += amount

        # highest category
        if category_totals[category] > highest_expense:
            highest_expense = category_totals[category]
            highest_category = category

    for row in income_rows:
        total_income += row[1]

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
        insights.append("⚠️ Expenses exceeded income")

    if savings_percent > 40:
        insights.append("💰 Strong savings habit")

    if highest_category != "None":
        insights.append(
            f"📊 Highest spending category: {highest_category}"
        )

    if len(monthly_expenses) >= 2:

        months = list(monthly_expenses.values())

        if months[-1] > months[-2]:
            insights.append("📈 Spending increased recently")
        else:
            insights.append("📉 Spending decreased recently")

    # ---------------- TOP 3 CATEGORIES ----------------
    top_categories = sorted(
        category_totals.items(),
        key=lambda x: x[1],
        reverse=True
    )[:3]

    return render_template(
        "reports.html",

        total_income=round(total_income, 2),
        total_expense=round(total_expense, 2),
        savings=round(savings, 2),
        savings_percent=savings_percent,

        health_score=health_score,

        top_categories=top_categories,

        category_totals=dict(category_totals),
        monthly_expenses=dict(monthly_expenses),

        insights=insights
    )

#---------goals-------------
@app.route("/goals", methods=["GET", "POST"])
def goals():

    if "user_id" not in session:
        return redirect("/")

    user_id = session["user_id"]

    conn = sqlite3.connect("database.db")
    c = conn.cursor()

    # ADD GOAL
    if request.method == "POST":

        goal_name = request.form.get("goal_name")

        target_amount = float(
            request.form.get("target_amount", 0)
        )

        current_amount = float(
            request.form.get("current_amount", 0)
        )

        monthly_saving = float(
            request.form.get("monthly_saving", 0)
        )

        c.execute("""
        INSERT INTO goals
        (user_id, goal_name, target_amount,
         current_amount, monthly_saving, created_at)

        VALUES (?,?,?,?,?,?)
        """, (

            user_id,
            goal_name,
            target_amount,
            current_amount,
            monthly_saving,
            datetime.now().strftime("%Y-%m-%d")

        ))

        conn.commit()

    # FETCH GOALS
    c.execute("""
    SELECT id, goal_name,
           target_amount,
           current_amount,
           monthly_saving

    FROM goals
    WHERE user_id=?

    ORDER BY id DESC
    """, (user_id,))

    rows = c.fetchall()

    conn.close()

    goals_data = []

    for row in rows:

        target = row[2]
        current = row[3]
        monthly = row[4]

        remaining = max(target - current, 0)

        months = (
            int(remaining / monthly)
            if monthly > 0 else 0
        )

        progress = (
            round((current / target) * 100, 1)
            if target > 0 else 0
        )

        suggested = round(target / 12, 2)

        if progress >= 80:
            status = "Almost There 🚀"

        elif progress >= 50:
            status = "On Track ✅"

        else:
            status = "Getting Started ⚡"

        goals_data.append({
            "id": row[0],
            "goal_name": row[1],
            "target": target,
            "current": current,
            "monthly": monthly,
            "remaining": remaining,
            "months": months,
            "progress": progress,
            "suggested": suggested,
            "status": status

        })

    return render_template(
        "goals.html",
        goals=goals_data
    )
#--------delete goal----------------
@app.route('/delete_goal/<int:goal_id>', methods=['POST'])
def delete_goal(goal_id):

    if "user_id" not in session:
        return redirect("/")

    conn = sqlite3.connect("database.db")

    c = conn.cursor()

    c.execute("""

    DELETE FROM goals

    WHERE id=? AND user_id=?

    """, (

        goal_id,
        session["user_id"]

    ))

    conn.commit()

    conn.close()

    return redirect('/goals')
#=========distribute savings=================
@app.route('/distribute_savings', methods=['POST'])
def distribute_savings():

    if "user_id" not in session:
        return redirect("/")

    user_id = session["user_id"]

    conn = sqlite3.connect("database.db")

    c = conn.cursor()

    # ---------------- TOTAL INCOME ----------------

    c.execute("""

    SELECT amount

    FROM income

    WHERE user_id=?

    """, (user_id,))

    income_rows = c.fetchall()

    total_income = sum(row[0] for row in income_rows)

    # ---------------- TOTAL EXPENSES ----------------

    c.execute("""

    SELECT amount

    FROM expenses

    WHERE user_id=?

    """, (user_id,))

    expense_rows = c.fetchall()

    total_expense = sum(row[0] for row in expense_rows)

    # ---------------- REMAINING ----------------

    remaining = total_income - total_expense

    if remaining <= 0:

        conn.close()

        return redirect('/goals')

    # ---------------- FETCH GOALS ----------------

    c.execute("""

    SELECT id,
           current_amount,
           target_amount,
           monthly_saving

    FROM goals

    WHERE user_id=?

    """, (user_id,))

    goals = c.fetchall()

    # ---------------- DISTRIBUTE ----------------

    for goal in goals:

        goal_id = goal[0]

        current_amount = goal[1]

        target_amount = goal[2]

        monthly_saving = goal[3]

        # REMAINING NEEDED
        needed = target_amount - current_amount

        if needed <= 0:
            continue

        add_amount = min(
            monthly_saving,
            remaining,
            needed
        )

        # UPDATE GOAL
        c.execute("""

        UPDATE goals

        SET current_amount =
            current_amount + ?

        WHERE id=?

        """, (

            add_amount,
            goal_id

        ))

        remaining -= add_amount

        if remaining <= 0:
            break

    # ---------------- RESET INCOME ----------------

    c.execute("""

    DELETE FROM income

    WHERE user_id=?

    """, (user_id,))

    # OPTIONAL:
    # ADD NEW ZERO INCOME ENTRY

    c.execute("""

    INSERT INTO income
    (user_id, date, amount)

    VALUES (?, ?, ?)

    """, (

        user_id,

        datetime.now().strftime("%Y-%m-%d"),

        0

    ))

    conn.commit()

    conn.close()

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

    file = request.files['receipt']

    if file:

        # OPEN IMAGE
        image = Image.open(file)

        # IMAGE PREPROCESSING
        image = image.convert('L')
        # ENLARGE IMAGE
        width, height = image.size

        image = image.resize(
            (width * 3, height * 3)
        )

        image = image.point(
            lambda x: 0 if x < 150 else 255
        )

        # OCR SETTINGS
        custom_config = r'--oem 3 --psm 11'

        text = pytesseract.image_to_string(
            image,
            config=custom_config
        )

        print("OCR TEXT:")
        print(text)

        # -------------------------
        # DETECT SHOP NAME
        # -------------------------

        lines = [
            line.strip()
            for line in text.split('\n')
            if line.strip()
        ]

        shop = "Receipt Expense"

        for line in lines:

            # IGNORE BAD LINES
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

        # -------------------------
        # DETECT AMOUNT
        # -------------------------

        amount = 0

        patterns = [

            r'total\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',

            r'grand total\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',

            r'amount\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)',

            r'net amount\s*[:\-]?\s*[₹Rs.\s]*(\d+(?:\.\d{1,2})?)'
        ]

        for pattern in patterns:

            match = re.search(
                pattern,
                text,
                re.IGNORECASE
            )

            if match:

                amount = match.group(1)
                break

        # FALLBACK METHOD
        if amount == 0:

            numbers = re.findall(
                r'\d+(?:\.\d{1,2})?',
                text
            )

            valid_numbers = []

            for n in numbers:

                try:

                    num = float(n)

                    # IGNORE SMALL VALUES
                    if num > 20:
                        valid_numbers.append(num)

                except:
                    pass

            if valid_numbers:
                amount = max(valid_numbers)

        amount = float(amount)

        # -------------------------
        # AI CATEGORY DETECTION
        # -------------------------

        cleaned_text = f"""
        Shop: {shop}

        Receipt:
        {text}
        """

        category = categorize_expense(
            cleaned_text
        )

        print("Shop:", shop)
        print("Amount:", amount)
        print("Category:", category)

        # -------------------------
        # SAVE TO DATABASE
        # -------------------------

        conn = sqlite3.connect('database.db')

        c = conn.cursor()

        c.execute("""

        INSERT INTO expenses (

            user_id,
            date,
            description,
            category,
            amount

        )

        VALUES (?, ?, ?, ?, ?)

        """, (

            session["user_id"],

            datetime.now().strftime(
                "%Y-%m-%d"
            ),

            shop,

            category,

            amount

        ))

        conn.commit()

        conn.close()

        return redirect('/dashboard')

    return "Upload Failed"
# ---------------- DELETE EXPENSE ----------------
@app.route('/delete_expense/<int:expense_id>', methods=['POST'])
def delete_expense(expense_id):
    if "user_id" not in session:
        return jsonify({"status": "error"})

    try:
        conn = sqlite3.connect("database.db")
        c = conn.cursor()

        c.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, session["user_id"])
        )

        conn.commit()
        conn.close()

        return jsonify({"status": "success"})

    except Exception as e:
        print("Delete Error:", e)
        return jsonify({"status": "error"})
# ---------------- CHAT ----------------
@app.route("/chat", methods=["POST"])
def chat():
    msg = request.json.get("message","")

    try:
        res = client.chat.completions.create(
            messages=[{"role":"user","content":msg}],
            model="llama-3.1-8b-instant"
        )
        reply = res.choices[0].message.content
    except:
        reply = "Error"

    return jsonify({"reply":reply})

# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)