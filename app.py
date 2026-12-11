import sqlite3
from flask import Flask, request, redirect, url_for, render_template
from flask import Flask, request, redirect, url_for, render_template, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "длинная-случайная-строка" 
DB_PATH = "instance/book.db"


def init_db():
    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author_id INTEGER NOT NULL,
            genre TEXT NOT NULL,
            year INTEGER NOT NULL,
            description TEXT NOT NULL,
            cover_url TEXT NOT NULL,
            total_copies INTEGER NOT NULL,
            available_copies INTEGER NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            is_admin BOOLEAN NOT NULL DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()


@app.route("/")
def index():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    new_books = conn.execute(
        "SELECT id, title, cover_url, year FROM books ORDER BY id DESC LIMIT 4"
    ).fetchall()
    conn.close()

    return render_template("index.html", new_books=new_books)

@app.route("/admin", methods=["GET", "POST"])
def admin():
    if request.method == "POST":
        title = request.form["title"]
        author_id = request.form["author_id"]
        genre = request.form["genre"]
        year = request.form["year"]
        description = request.form["description"]
        cover_url = request.form["cover_url"]
        total_copies = request.form["total_copies"]
        available_copies = request.form["available_copies"]

        conn = sqlite3.connect(DB_PATH)
        conn.execute(
            "INSERT INTO books (title, author_id, genre, year, description, cover_url, total_copies, available_copies) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (title, author_id, genre, year, description, cover_url, total_copies, available_copies),
        )
        conn.commit()
        conn.close()

        return redirect(url_for("admin"))

    return render_template("admin.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        full_name = request.form["full_name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = sqlite3.connect(DB_PATH)
        try:
            conn.execute(
                "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
                (full_name, email, generate_password_hash(password)),
            )
            conn.commit()
        except sqlite3.IntegrityError: 
            flash("Пользователь с такой почтой уже существует")
            return redirect(url_for("register"))
        finally:
            conn.close()

        return redirect(url_for("login"))

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row  
        user = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email,)
        ).fetchone()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["full_name"] = user["full_name"]
            session["is_admin"] = user["is_admin"]
            if user["is_admin"]:
                return redirect(url_for("admin"))
            return redirect(url_for("index"))

        flash("Неверная почта или пароль")
        return redirect(url_for("login"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)