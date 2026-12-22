import os
import sqlite3
from functools import wraps
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, send_from_directory
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)

app.secret_key = "notes_sharing_secret_key_2026"

# Project folders
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
DATABASE = os.path.join(BASE_DIR, "notes.db")

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)

ALLOWED_EXTENSIONS = {"pdf"}


# Database connection
def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# Create database tables
def init_db():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            subject TEXT NOT NULL,
            semester TEXT NOT NULL,
            filename TEXT NOT NULL,
            user_id INTEGER,
            upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    conn.commit()
    conn.close()


# Login required decorator
def login_required(route):
    @wraps(route)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please login first.")
            return redirect(url_for("login"))
        return route(*args, **kwargs)
    return wrapper


# Check PDF file
def allowed_file(filename):
    return (
        "." in filename and
        filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# Home page
@app.route("/")
def home():
    conn = get_db()
    notes = conn.execute(
        "SELECT notes.*, users.name FROM notes "
        "JOIN users ON notes.user_id = users.id "
        "ORDER BY notes.upload_date DESC LIMIT 6"
    ).fetchall()
    conn.close()

    return render_template("index.html", notes=notes)


# User registration
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        if not name or not email or not password:
            flash("All fields are required.")
            return redirect(url_for("register"))

        if len(password) < 6:
            flash("Password must contain at least 6 characters.")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)

        conn = get_db()
        try:
            conn.execute(
                "INSERT INTO users (name, email, password) VALUES (?, ?, ?)",
                (name, email, hashed_password)
            )
            conn.commit()
            flash("Registration successful! Please login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("Email already registered.")
        finally:
            conn.close()

    return render_template("register.html")


# User login
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            flash("Login successful!")
            return redirect(url_for("home"))

        flash("Invalid email or password.")

    return render_template("login.html")


# Logout
@app.route("/logout")
def logout():
    session.clear()
    flash("You have logged out.")
    return redirect(url_for("home"))


# Browse notes
@app.route("/browse")
def browse():
    search = request.args.get("search", "").strip()
    conn = get_db()

    notes = conn.execute("""
        SELECT notes.*, users.name
        FROM notes
        JOIN users ON notes.user_id = users.id
        WHERE notes.title LIKE ?
           OR notes.subject LIKE ?
           OR notes.semester LIKE ?
        ORDER BY notes.upload_date DESC
    """, (f"%{search}%", f"%{search}%", f"%{search}%")).fetchall()

    conn.close()
    return render_template("browse.html", notes=notes, search=search)


# Upload notes
@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        title = request.form["title"].strip()
        subject = request.form["subject"].strip()
        semester = request.form["semester"].strip()
        file = request.files.get("file")

        if not title or not subject or not semester:
            flash("Please fill all the fields.")
            return redirect(url_for("upload"))

        if not file or file.filename == "":
            flash("Please select a PDF file.")
            return redirect(url_for("upload"))

        if not allowed_file(file.filename):
            flash("Only PDF files are allowed.")
            return redirect(url_for("upload"))

        safe_name = secure_filename(file.filename)
        if not safe_name:
            flash("Invalid filename.")
            return redirect(url_for("upload"))

        filename = f"{session['user_id']}_{os.urandom(8).hex()}_{safe_name}"
        file.save(os.path.join(UPLOAD_FOLDER, filename))

        conn = get_db()
        conn.execute("""
            INSERT INTO notes (title, subject, semester, filename, user_id)
            VALUES (?, ?, ?, ?, ?)
        """, (title, subject, semester, filename, session["user_id"]))

        conn.commit()
        conn.close()

        flash("Notes uploaded successfully!")
        return redirect(url_for("browse"))

    return render_template("upload.html")


# My uploads
@app.route("/my_uploads")
@login_required
def my_uploads():
    conn = get_db()
    notes = conn.execute(
        "SELECT * FROM notes WHERE user_id = ? ORDER BY upload_date DESC",
        (session["user_id"],)
    ).fetchall()
    conn.close()

    return render_template("my_uploads.html", notes=notes)


# Download notes
@app.route("/download/<int:note_id>")
def download(note_id):
    conn = get_db()
    note = conn.execute(
        "SELECT filename FROM notes WHERE id = ?", (note_id,)
    ).fetchone()
    conn.close()

    if not note:
        flash("Notes not found.")
        return redirect(url_for("browse"))

    return send_from_directory(
        UPLOAD_FOLDER, note["filename"], as_attachment=True
    )


# Delete notes
@app.route("/delete/<int:note_id>", methods=["POST"])
@login_required
def delete(note_id):
    conn = get_db()
    note = conn.execute(
        "SELECT * FROM notes WHERE id = ? AND user_id = ?",
        (note_id, session["user_id"])
    ).fetchone()

    if note:
        file_path = os.path.join(UPLOAD_FOLDER, note["filename"])

        if os.path.isfile(file_path):
            os.remove(file_path)

        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        conn.commit()
        flash("Notes deleted successfully.")
    else:
        flash("Notes not found or unauthorized.")

    conn.close()
    return redirect(url_for("my_uploads"))


# Handle large files
@app.errorhandler(413)
def file_too_large(error):
    flash("File size must be less than 10 MB.")
    return redirect(url_for("upload"))


# Start application
if __name__ == "__main__":
    init_db()
    app.run(debug=True)