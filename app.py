
# ==========================================
# SLEEPSENSE AI
# Flask Backend
# ==========================================

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from dotenv import load_dotenv
import os
import joblib
import json
import pandas as pd
from pathlib import Path

from db import get_db_connection

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is missing from .env")

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Project paths
BASE_DIR = Path(__file__).resolve().parent
MODEL_DIR = BASE_DIR / "models"

# Load trained SVM model
svm_model = joblib.load(
    MODEL_DIR / "sleepsense_svm_model.pkl"
)

# Load model metadata
with open(MODEL_DIR / "sleepsense_metadata.json") as file:
    metadata = json.load(file)

FEATURES = metadata["features"]


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/prediction")
def prediction():

    if "student_id" not in session:
        flash("Please log in to access AI prediction.", "error")
        return redirect(url_for("login"))

    return render_template("prediction.html")

@app.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")


# ==========================================
# STUDENT REGISTRATION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        # Validate empty fields
        if not full_name or not email or not password or not confirm_password:
            flash("Please complete all fields.", "error")
            return render_template("register.html")

        # Validate name
        if len(full_name) > 100:
            flash("Full name must not exceed 100 characters.", "error")
            return render_template("register.html")

        # Basic email validation
        if "@" not in email or "." not in email.split("@")[-1] or len(email) > 150:
            flash("Please enter a valid email address.", "error")
            return render_template("register.html")

        # Validate password
        if len(password) < 8:
            flash("Password must contain at least 8 characters.", "error")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "error")
            return render_template("register.html")

        connection = None
        cursor = None

        try:
            connection = get_db_connection()

            if connection is None:
                flash("Database connection failed. Please try again.", "error")
                return render_template("register.html")

            cursor = connection.cursor()

            # Check duplicate email
            cursor.execute(
                "SELECT student_id FROM students WHERE email = %s",
                (email,)
            )

            if cursor.fetchone():
                flash("This email is already registered.", "error")
                return render_template("register.html")

            # Hash password
            password_hash = generate_password_hash(
            password,
            method="pbkdf2:sha256:600000"
            )

            # Save student
            cursor.execute(
                """
                INSERT INTO students (full_name, email, password_hash)
                VALUES (%s, %s, %s)
                """,
                (full_name, email, password_hash)
            )

            connection.commit()

            flash("Registration successful! You can now log in.", "success")
            return redirect(url_for("register"))

        except Exception as error:
            if connection:
                connection.rollback()

            print("Registration Error:", error)
            flash("Registration failed. Please try again.", "error")

        finally:
            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

    return render_template("register.html")


# ==========================================
# STUDENT LOGIN
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter your email and password.", "error")
            return render_template("login.html")

        connection = None
        cursor = None

        try:
            connection = get_db_connection()

            if connection is None:
                flash("Database connection failed. Please try again.", "error")
                return render_template("login.html")

            cursor = connection.cursor(dictionary=True)

            cursor.execute(
                """
                SELECT student_id, full_name, email, password_hash
                FROM students
                WHERE email = %s
                """,
                (email,)
            )

            student = cursor.fetchone()

            if student and check_password_hash(
                student["password_hash"], password
            ):

                session.clear()

                session["student_id"] = student["student_id"]
                session["student_name"] = student["full_name"]
                session["student_email"] = student["email"]

                flash("Login successful! Welcome back.", "success")

                return redirect(url_for("student_dashboard"))

            flash("Invalid email or password.", "error")

        except Exception as error:
            print("Login Error:", error)
            flash("Unable to log in. Please try again.", "error")

        finally:
            if cursor:
                cursor.close()

            if connection and connection.is_connected():
                connection.close()

    return render_template("login.html")


# ==========================================
# STUDENT LOGOUT
# ==========================================

@app.route("/logout")
def logout():

    session.clear()

    flash("You have successfully logged out.", "success")

    return redirect(url_for("login"))



# ==========================================
# STUDENT DASHBOARD
# ==========================================

@app.route("/student-dashboard")
def student_dashboard():

    if "student_id" not in session:
        flash("Please log in to access your dashboard.", "error")
        return redirect(url_for("login"))

    connection = get_db_connection()

    if connection is None:
        flash("Unable to connect to the database.", "error")
        return redirect(url_for("login"))

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT prediction_id, stress_level, created_at
            FROM predictions
            WHERE student_id = %s
            ORDER BY created_at DESC
        """, (session["student_id"],))

        prediction_history = cursor.fetchall()

        return render_template(
            "student_dashboard.html",
            student_name=session["student_name"],
            student_email=session["student_email"],
            prediction_history=prediction_history
        )

    except Exception as error:
        print("Dashboard Error:", error)
        flash("Unable to load prediction history.", "error")

        return render_template(
            "student_dashboard.html",
            student_name=session["student_name"],
            student_email=session["student_email"],
            prediction_history=[]
        )

    finally:
        if cursor:
            cursor.close()
        connection.close()


# ==========================================
# PREDICTION DETAILS
# ==========================================

@app.route("/prediction-details/<int:prediction_id>")
def prediction_details(prediction_id):

    if "student_id" not in session:
        flash("Please log in to view prediction details.", "error")
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()

        if connection is None:
            flash("Database connection failed.", "error")
            return redirect(url_for("student_dashboard"))

        cursor = connection.cursor(dictionary=True)

        # Retrieve only the selected student's prediction
        cursor.execute("""
            SELECT prediction_id, stress_level, input_data, created_at
            FROM predictions
            WHERE prediction_id = %s
            AND student_id = %s
        """, (
            prediction_id,
            session["student_id"]
        ))

        prediction_record = cursor.fetchone()

        if not prediction_record:
            flash("Prediction record not found.", "error")
            return redirect(url_for("student_dashboard"))

        # Decode stored JSON data
        input_data = prediction_record["input_data"]

        if isinstance(input_data, str):
            input_data = json.loads(input_data)

        prediction_record["input_data"] = input_data

        return render_template(
            "prediction_details.html",
            prediction=prediction_record
        )

    except Exception as error:
        print("Prediction Details Error:", error)
        flash("Unable to load prediction details.", "error")
        return redirect(url_for("student_dashboard"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()





# ==========================================
# AI PREDICTION
# ==========================================

@app.route("/predict", methods=["POST"])
def predict():

    if "student_id" not in session:
        flash("Please log in before generating a prediction.", "error")
        return redirect(url_for("login"))

    connection = None
    cursor = None

    try:
        # Collect input values
        input_data = {}

        for feature in FEATURES:
            input_data[feature] = float(
                request.form[feature]
            )

        # Convert inputs to DataFrame
        input_df = pd.DataFrame(
            [input_data],
            columns=FEATURES
        )

        # Generate SVM prediction
        prediction_result = svm_model.predict(input_df)[0]

        # Connect to MySQL
        connection = get_db_connection()

        if connection is None:
            raise Exception("Database connection failed.")

        cursor = connection.cursor()

        # Save prediction under logged-in student
        cursor.execute(
            """
            INSERT INTO predictions
            (student_id, stress_level, input_data)
            VALUES (%s, %s, %s)
            """,
            (
                session["student_id"],
                prediction_result,
                json.dumps(input_data)
            )
        )

        connection.commit()

        # Display prediction result
        return render_template(
            "prediction.html",
            prediction=prediction_result,
            input_data=input_data
        )

    except Exception as error:

        if connection:
            connection.rollback()

        print("Prediction Error:", error)

        return render_template(
            "prediction.html",
            error="Unable to save your prediction. Please try again."
        )

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    app.run(
        debug=True,
        host="127.0.0.1",
        port=5001
    )
