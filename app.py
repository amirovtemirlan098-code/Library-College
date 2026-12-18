import sqlite3
from flask import Flask, request, redirect, url_for, render_template
from flask import Flask, request, redirect, url_for, render_template, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
import os
import uuid
app = Flask(__name__)
app.secret_key = "длинная-случайная-строка" 
DB_PATH = "instance/book.db"


UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024 
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

TABLES = {
    "books":   {"label": "Книги",   "columns": ["id", "title", "author_id", "genre", "year", "total_copies", "available_copies"]},
    "authors": {"label": "Авторы",  "columns": ["id", "full_name", "bio"]},
    "users":   {"label": "Пользователи", "columns": ["id", "full_name", "email", "is_admin"]},
}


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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS authors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            bio TEXT NOT NULL
            )
        """)

    conn.commit()
    conn.close()


@app.route("/")
def index():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    new_books = conn.execute(
        "SELECT id, title, cover_url, year FROM books ORDER BY id DESC LIMIT 8"
    ).fetchall()
    conn.close()

    return render_template("index.html", new_books=new_books)

@app.route("/catalog")
def catalog():
    q = request.args.get("q", "").strip()
    genre = request.args.get("genre", "").strip()

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    # LIKE в SQLite не различает регистр только для латиницы, поэтому для русского добавляем свою функцию
    conn.create_function("PYLOWER", 1, lambda s: s.lower() if s else "")

    sql = """
        SELECT b.id, b.title, b.genre, b.year, b.cover_url, b.available_copies,
               a.full_name AS author
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        WHERE 1 = 1
    """
    params = []

    if q:
        sql += " AND (PYLOWER(b.title) LIKE ? OR PYLOWER(a.full_name) LIKE ?)"
        params += [f"%{q.lower()}%", f"%{q.lower()}%"]
    if genre:
        sql += " AND b.genre = ?"
        params.append(genre)

    sql += " ORDER BY b.title"

    books = conn.execute(sql, params).fetchall()
    genres = [r["genre"] for r in conn.execute(
        "SELECT DISTINCT genre FROM books ORDER BY genre"
    ).fetchall()]
    conn.close()

    return render_template("catalog.html", books=books, genres=genres, q=q, genre=genre)

@app.template_filter("cover")
def cover_filter(path):
    if not path:
        return url_for("static", filename="img/no-cover.png")  
    if path.startswith(("http://", "https://")):
        return path                                            
    return url_for("static", filename=path)

@app.route("/admin", methods=["GET", "POST"])
def admin():
    if not session.get("is_admin"):
        return redirect(url_for("login"))

    if request.method == "POST":
        form_type = request.form.get("form_type")

        # добавить книгу 
        if form_type == "book":
            title = request.form["title"]
            author_id = request.form["author_id"]
            genre = request.form["genre"]
            year = request.form["year"]
            description = request.form["description"]
            total_copies = request.form["total_copies"]
            available_copies = request.form["available_copies"]

            cover = request.files.get("cover")
            if not cover or cover.filename == "" or not allowed_file(cover.filename):
                flash("Загрузите картинку в формате png, jpg, jpeg, webp или gif")
                return redirect(url_for("admin"))

            ext = cover.filename.rsplit(".", 1)[1].lower()
            filename = f"{uuid.uuid4().hex}.{ext}"   # уникальное имя, чтобы файлы не затирали друг друга
            cover.save(os.path.join(UPLOAD_FOLDER, filename))
            cover_url = f"uploads/{filename}"

            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "INSERT INTO books (title, author_id, genre, year, description, cover_url, total_copies, available_copies) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (title, author_id, genre, year, description, cover_url, total_copies, available_copies),
            )
            conn.commit()
            conn.close()

        #  добавить автора 
        elif form_type == "author":
            full_name = request.form["full_name"].strip()
            bio = request.form.get("bio", "")

            conn = sqlite3.connect(DB_PATH)
            conn.execute(
                "INSERT INTO authors (full_name, bio) VALUES (?, ?)",
                (full_name, bio),
            )
            conn.commit()
            conn.close()

        return redirect(url_for("admin"))

    # показать таблицу 
    current = request.args.get("table", "books")
    if current not in TABLES:
        current = "books"

    columns = TABLES[current]["columns"]

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        f"SELECT {', '.join(columns)} FROM {current} ORDER BY id"
    ).fetchall()
    conn.close()

    return render_template(
        "admin.html",
        tables=TABLES,
        current=current,
        columns=columns,
        rows=rows,
    )

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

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