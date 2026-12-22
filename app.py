import sqlite3
from flask import Flask, request, redirect, url_for, render_template,session, flash , abort
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, timedelta
import os
import uuid
import secrets
app = Flask(__name__)
app.secret_key = "<LibrariCollegeIT>#6" 
os.makedirs(app.instance_path, exist_ok=True)       
DB_PATH = os.path.join(app.instance_path, "book.db")
RESERVE_DAYS = 2
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   

@app.before_request
def auto_cancel_reservations():
    if request.endpoint in (None, "static"):
        return
    limit = (date.today() - timedelta(days=RESERVE_DAYS)).isoformat()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, book_id FROM booking WHERE status = 'reserved' AND booking_date < ?", (limit,)
    ).fetchall()
    for r in rows:
        conn.execute("UPDATE booking SET status = 'cancelled' WHERE id = ?", (r["id"],))
        conn.execute(
            "UPDATE books SET available_copies = MIN(available_copies + 1, total_copies) WHERE id = ?",
            (r["book_id"],),
        )
    conn.commit()
    conn.close()

    
def make_code(conn):
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(6))
        if not conn.execute("SELECT 1 FROM booking WHERE code = ?", (code,)).fetchone():
            return code

UPLOAD_FOLDER = os.path.join(app.root_path, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024 
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
LOAN_OPTIONS = [7, 14, 21, 30]
TABLES = {
    "books":   {"label": "Книги",   "columns": ["id", "title", "author_id", "genre", "year", "total_copies", "available_copies"]},
    "authors": {"label": "Авторы",  "columns": ["id", "full_name", "bio"]},
    "users":   {"label": "Пользователи", "columns": ["id", "full_name", "email", "is_admin"]},
    "booking": {"label": "Выдачи", "columns": ["id", "user_id", "book_id", "booking_date", "return_date", "status"]},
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
    conn.execute("""
        CREATE TABLE IF NOT EXISTS booking (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            booking_date TEXT NOT NULL,
            return_date TEXT NOT NULL,
            status TEXT NOT NULL,
            code TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (book_id) REFERENCES books(id)
        )
    """)

    conn.commit()
    conn.close()


@app.route("/")
def index():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    new_books = conn.execute(
        "SELECT id, title, cover_url, year, description FROM books ORDER BY id DESC LIMIT 8"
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
        
        elif form_type == "issue":
            code = request.form.get("code", "").strip().upper()

            conn = sqlite3.connect(DB_PATH)
            conn.row_factory = sqlite3.Row
            row = conn.execute("""
                SELECT k.id, k.booking_date, k.return_date,
                       u.full_name, b.title
                FROM booking k
                JOIN users u ON u.id = k.user_id
                JOIN books b ON b.id = k.book_id
                WHERE k.code = ? AND k.status = 'reserved'
            """, (code,)).fetchone()

            if row is None:
                flash("Код не найден или уже использован", "error")
            else:
                days = (date.fromisoformat(row["return_date"]) - date.fromisoformat(row["booking_date"])).days
                today = date.today()
                due = today + timedelta(days=days)         # срок считается с дня выдачи
                conn.execute(
                    "UPDATE booking SET status = 'active', booking_date = ?, return_date = ? WHERE id = ?",
                    (today.isoformat(), due.isoformat(), row["id"]),
                )
                conn.commit()
                flash(f"Выдано: «{row['title']}», читатель {row['full_name']}. "
                      f"Вернуть до {due.strftime('%d.%m.%Y')}", "success")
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


@app.route("/book/<int:book_id>")
def book_page(book_id):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    book = conn.execute("""
        SELECT b.*, a.full_name AS author, a.bio AS author_bio
        FROM books b
        LEFT JOIN authors a ON a.id = b.author_id
        WHERE b.id = ?
    """, (book_id,)).fetchone()

    active_loan = None
    if book and session.get("user_id"):
        active_loan = conn.execute(
            "SELECT * FROM booking WHERE user_id = ? AND book_id = ? AND status IN ('reserved', 'active')",
            (session["user_id"], book_id),
        ).fetchone()
    conn.close()

    if book is None:
        abort(404)

    return render_template("book.html", book=book,
                           loan_options=LOAN_OPTIONS, active_loan=active_loan)


@app.route("/book/<int:book_id>/borrow", methods=["POST"])
def borrow(book_id):
    if not session.get("user_id"):
        flash("Войдите, чтобы забронировать книгу", "error")
        return redirect(url_for("login"))

    try:
        days = int(request.form.get("days", 0))
    except ValueError:
        days = 0
    if days not in LOAN_OPTIONS:
        flash("Выберите срок из списка", "error")
        return redirect(url_for("book_page", book_id=book_id))

    conn = sqlite3.connect(DB_PATH)
    try:
        already = conn.execute(
            "SELECT 1 FROM booking WHERE user_id = ? AND book_id = ? AND status IN ('reserved', 'active')",
            (session["user_id"], book_id),
        ).fetchone()
        if already:
            flash("Эта книга уже забронирована или у вас на руках", "error")
            return redirect(url_for("book_page", book_id=book_id))

        cur = conn.execute(
            "UPDATE books SET available_copies = available_copies - 1 "
            "WHERE id = ? AND available_copies > 0", (book_id,)
        )
        if cur.rowcount == 0:
            flash("Свободных экземпляров нет", "error")
            return redirect(url_for("book_page", book_id=book_id))

        today = date.today()
        due = today + timedelta(days=days)      # временная дата, при выдаче пересчитается
        code = make_code(conn)
        conn.execute(
            "INSERT INTO booking (user_id, book_id, booking_date, return_date, status, code) "
            "VALUES (?, ?, ?, ?, 'reserved', ?)",
            (session["user_id"], book_id, today.isoformat(), due.isoformat(), code),
        )
        conn.commit()
    finally:
        conn.close()

    flash(f"Книга забронирована. Назовите библиотекарю код {code}", "success")
    return redirect(url_for("my_books"))

@app.route("/loan/<int:loan_id>/cancel", methods=["POST"])
def cancel_booking(loan_id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT book_id FROM booking WHERE id = ? AND user_id = ? AND status = 'reserved'",
        (loan_id, session["user_id"]),
    ).fetchone()
    if row:
        conn.execute("UPDATE booking SET status = 'cancelled' WHERE id = ?", (loan_id,))
        conn.execute(
            "UPDATE books SET available_copies = MIN(available_copies + 1, total_copies) WHERE id = ?",
            (row["book_id"],),
        )
        conn.commit()
        flash("Бронь отменена", "success")
    conn.close()
    return redirect(url_for("my_books"))


@app.route("/my-books")
def my_books():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    loans = conn.execute("""
        SELECT k.id, k.booking_date, k.return_date, k.status, k.code,
               CAST(julianday(k.return_date) - julianday(k.booking_date) AS INTEGER) AS days,
               b.id AS book_id, b.title, b.cover_url,
               a.full_name AS author
        FROM booking k
        JOIN books b ON b.id = k.book_id
        LEFT JOIN authors a ON a.id = b.author_id
        WHERE k.user_id = ?
        ORDER BY (k.status IN ('returned', 'cancelled')), k.return_date
    """, (session["user_id"],)).fetchall()
    conn.close()

    return render_template("my_books.html", loans=loans, today=date.today().isoformat())


@app.route("/loan/<int:loan_id>/return", methods=["POST"])
def return_book(loan_id):
    if not session.get("user_id"):
        return redirect(url_for("login"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    loan = conn.execute(
        "SELECT book_id FROM booking WHERE id = ? AND user_id = ? AND status = 'active'",
        (loan_id, session["user_id"]),
    ).fetchone()
    if loan:
        conn.execute("UPDATE booking SET status = 'returned' WHERE id = ?", (loan_id,))
        conn.execute(
            "UPDATE books SET available_copies = MIN(available_copies + 1, total_copies) WHERE id = ?",
            (loan["book_id"],),
        )
        conn.commit()
        flash("Книга возвращена", "success")
    conn.close()
    return redirect(url_for("my_books"))

@app.template_filter("ru_date")
def ru_date(value):
    return date.fromisoformat(value).strftime("%d.%m.%Y")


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

@app.errorhandler(404)
def page_not_found(e):
    return render_template("404.html"), 404

if __name__ == "__main__":
    init_db()
    app.run(debug=True)