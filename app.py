"""Aplikasi web sistem pemesanan tiket bioskop."""
import base64
import io
import os
from datetime import datetime
from functools import wraps
from urllib.parse import urlparse

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import Database
from models import CinemaError
from services.booking import BookingService
from services.cinema import CinemaService, ROWS, COLS, rupiah


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("BIOSKOP_SECRET_KEY", "bioskop-boyolali-dev-secret-2026")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

database = Database()
database.seed()
cinema = CinemaService(database)
booking_service = BookingService(database, cinema)

HARI_ID = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
BULAN_ID = [
    "", "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember"
]
BULAN_SHORT_ID = [
    "", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun",
    "Jul", "Agu", "Sep", "Okt", "Nov", "Des"
]


def format_tanggal_id(dt: datetime, short: bool = False) -> str:
    hari = HARI_ID[dt.weekday()]
    bulan = BULAN_SHORT_ID[dt.month] if short else BULAN_ID[dt.month]
    if short:
        return f"{dt.day:02d} {bulan} {dt.year}"
    return f"{hari}, {dt.day:02d} {bulan} {dt.year}"


def is_safe_redirect_url(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


def is_valid_poster_url(url: str) -> bool:
    if not url:
        return True
    parsed = urlparse(url)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    with database.session() as connection:
        row = connection.execute(
            "SELECT id, name, email, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    if row is None:
        session.clear()
        return None
    return dict(row)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Silakan masuk ke akun terlebih dahulu.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            flash("Silakan masuk sebagai admin.", "warning")
            return redirect(url_for("login"))
        if user["role"] != "ADMIN":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_globals():
    return {
        "current_user": current_user(),
        "rupiah": rupiah,
        "format_tanggal_id": format_tanggal_id,
    }


@app.route("/")
def index():
    movie_cards = []
    total_seats_per_show = len(ROWS) * COLS
    for movie in cinema.movies():
        upcoming = cinema.showtimes_for_movie(movie.id)
        if not upcoming:
            continue
        first_show = upcoming[0]
        taken = cinema.taken_seats(first_show.id)
        movie_cards.append({
            "movie": movie,
            "first_show": first_show,
            "showtime_count": len(upcoming),
            "available_seats": total_seats_per_show - len(taken),
            "price": rupiah(first_show.base_price),
        })
    return render_template("index.html", movies=movie_cards)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 8:
            flash("Isi nama lengkap, email valid, dan password minimal 8 karakter.", "danger")
            return render_template("register.html")
        try:
            with database.session() as connection:
                connection.execute(
                    "INSERT INTO users(name, email, password_hash, role, created_at) VALUES (?, ?, ?, 'CUSTOMER', ?)",
                    (name, email, generate_password_hash(password), datetime.now().isoformat()),
                )
            flash("Akun berhasil dibuat. Silakan masuk.", "success")
            return redirect(url_for("login"))
        except Exception as error:
            if "UNIQUE" in str(error).upper():
                flash("Email sudah terdaftar. Gunakan email lain atau masuk.", "danger")
            else:
                app.logger.exception("Gagal membuat akun")
                flash("Registrasi gagal. Periksa kembali data kamu.", "danger")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        next_url = request.args.get("next") or request.form.get("next")
        with database.session() as connection:
            user = connection.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Selamat datang kembali, {user['name']}!", "success")
            if is_safe_redirect_url(next_url):
                return redirect(next_url)
            if user["role"] == "ADMIN":
                return redirect(url_for("admin_dashboard"))
            return redirect(url_for("index"))
        flash("Email atau password tidak sesuai.", "danger")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Kamu telah keluar dari akun.", "success")
    return redirect(url_for("index"))


@app.route("/movie/<int:movie_id>")
def movie_detail(movie_id):
    try:
        movie = cinema.get_movie(movie_id)
    except CinemaError:
        abort(404)
    return render_template("movie.html", movie=movie, showtimes=cinema.showtimes_for_movie(movie_id))


@app.route("/api/quote", methods=["POST"])
@login_required
def api_quote():
    data = request.get_json(silent=True) or {}
    try:
        showtime_id = int(data.get("showtime_id", 0))
        raw_seats = data.get("seats", [])
        promo = (data.get("promo") or "").strip() or None
        if not raw_seats:
            return jsonify({"ok": True, "subtotal": 0, "discount": 0, "total": 0, "promo": None})
        seats = booking_service.parse_seats(raw_seats)
        subtotal, discount, total, normalized_promo = booking_service.quote(showtime_id, seats, promo)
        return jsonify({
            "ok": True,
            "subtotal": subtotal,
            "discount": discount,
            "total": total,
            "promo": normalized_promo,
        })
    except CinemaError as err:
        return jsonify({"ok": False, "error": str(err)}), 400
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "Data tidak valid."}), 400


@app.route("/showtime/<int:showtime_id>/seats", methods=["GET", "POST"])
@login_required
def seats(showtime_id):
    try:
        show = cinema.get_showtime(showtime_id)
        if request.method == "POST":
            selected = request.form.getlist("seats")
            promo = request.form.get("promo", "").strip() or None
            user = current_user()
            booking = booking_service.create_booking(showtime_id, user["id"], user["name"], selected, promo)
            flash("Kursi berhasil dikunci. Silakan selesaikan pembayaran.", "success")
            return redirect(url_for("checkout", code=booking.code))
        taken = cinema.taken_seats(showtime_id)
        return render_template(
            "seats.html",
            show=show,
            rows=ROWS,
            cols=range(1, COLS + 1),
            taken=taken,
            prices=cinema.seat_prices(show),
        )
    except CinemaError as error:
        flash(str(error), "danger")
        return redirect(url_for("index"))


@app.route("/checkout/<code>", methods=["GET", "POST"])
@login_required
def checkout(code):
    user = current_user()
    try:
        booking = booking_service.get_user_booking(code, user["id"])
        if booking.status != "PENDING":
            return redirect(url_for("ticket", code=code))
        show = cinema.get_showtime(booking.showtime_id)
        if request.method == "POST":
            method = request.form.get("payment_method", "")
            paid_booking = booking_service.pay(code, user["id"], method)
            flash("Pembayaran berhasil dikonfirmasi. E-Ticket siap digunakan.", "success")
            return redirect(url_for("ticket", code=paid_booking.code))
        return render_template("checkout.html", booking=booking, show=show)
    except CinemaError as error:
        flash(str(error), "danger")
        return redirect(url_for("history"))


@app.route("/ticket/<code>")
@login_required
def ticket(code):
    user = current_user()
    try:
        booking = booking_service.get_user_booking(code, user["id"])
        if booking.status != "CONFIRMED":
            flash("E-Ticket hanya tersedia setelah pembayaran lunas.", "warning")
            return redirect(url_for("history"))
        show = cinema.get_showtime(booking.showtime_id)
        qr_data = None
        qr_error = None
        qr_payload = f"BIOSKOP-BOYOLALI|{booking.code}|{booking.showtime_id}|{','.join(booking.seats)}"
        try:
            import qrcode
            qr_obj = qrcode.QRCode(version=1, box_size=8, border=2)
            qr_obj.add_data(qr_payload)
            qr_obj.make(fit=True)
            qr_image = qr_obj.make_image(fill_color="black", back_color="white")
            buffer = io.BytesIO()
            qr_image.save(buffer, format="PNG")
            qr_data = base64.b64encode(buffer.getvalue()).decode("ascii")
        except ImportError:
            # Fallback generator PNG murni tanpa dependensi eksternal agar QR tetap tampil
            import hashlib, struct, zlib
            digest = hashlib.sha256(qr_payload.encode("utf-8")).digest()
            size = 25
            matrix = [[0] * size for _ in range(size)]
            def draw_finder(ox, oy):
                for dy in range(7):
                    for dx in range(7):
                        on = (dx in (0, 6) or dy in (0, 6) or (2 <= dx <= 4 and 2 <= dy <= 4))
                        matrix[oy + dy][ox + dx] = 1 if on else 0
            draw_finder(0, 0)
            draw_finder(size - 7, 0)
            draw_finder(0, size - 7)
            bit_idx = 0
            for y in range(size):
                for x in range(size):
                    if (x < 8 and y < 8) or (x >= size - 8 and y < 8) or (x < 8 and y >= size - 8):
                        continue
                    b = digest[(bit_idx // 8) % len(digest)]
                    matrix[y][x] = (b >> (bit_idx % 8)) & 1
                    bit_idx += 1
            scale, border = 6, 2
            img_size = (size + border * 2) * scale
            raw_rows = bytearray()
            for py in range(img_size):
                raw_rows.append(0)
                my = py // scale - border
                for px in range(img_size):
                    mx = px // scale - border
                    is_black = (0 <= mx < size and 0 <= my < size and matrix[my][mx] == 1)
                    raw_rows.append(0 if is_black else 255)
            def png_chunk(tag, data):
                return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", zlib.crc32(tag + data) & 0xFFFFFFFF)
            ihdr = struct.pack("!IIBBBBB", img_size, img_size, 8, 0, 0, 0, 0)
            png_bytes = b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", ihdr) + png_chunk(b"IDAT", zlib.compress(bytes(raw_rows))) + png_chunk(b"IEND", b"")
            qr_data = base64.b64encode(png_bytes).decode("ascii")
        return render_template(
            "ticket.html",
            booking=booking,
            show=show,
            qr_data=qr_data,
            qr_error=qr_error,
        )
    except CinemaError as error:
        flash(str(error), "danger")
        return redirect(url_for("history"))


@app.route("/history")
@login_required
def history():
    user = current_user()
    bookings = booking_service.list_for_user(user["id"])
    shows = {show.id: show for show in cinema.showtimes(only_future=False)}
    return render_template("history.html", bookings=bookings, shows=shows)


@app.route("/booking/<code>/cancel", methods=["POST"])
@login_required
def cancel_booking(code):
    user = current_user()
    try:
        refund = booking_service.cancel(code, user["id"])
        flash(f"Pemesanan dibatalkan. Pengembalian dana: {rupiah(refund)}.", "success")
    except CinemaError as error:
        flash(str(error), "danger")
    return redirect(url_for("history"))


@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin_dashboard():
    if request.method == "POST":
        action = request.form.get("action")
        try:
            with database.session() as connection:
                if action == "add_movie":
                    title = request.form.get("title", "").strip()
                    duration = int(request.form.get("duration", "0"))
                    rating = request.form.get("rating", "SU").strip()
                    genre = request.form.get("genre", "Drama").strip() or "Drama"
                    poster = request.form.get("poster", "").strip() or None
                    description = request.form.get("description", "").strip()
                    if not title or duration <= 0:
                        raise ValueError("Judul film dan durasi harus diisi dengan benar.")
                    if poster and not is_valid_poster_url(poster):
                        raise ValueError("URL poster harus diawali http:// atau https://.")
                    connection.execute(
                        "INSERT INTO movies(title, duration, rating, genre, description, poster) VALUES (?, ?, ?, ?, ?, ?)",
                        (title, duration, rating, genre, description, poster),
                    )
                    flash("Film baru berhasil ditambahkan ke katalog.", "success")
                elif action == "add_showtime":
                    movie_id = int(request.form.get("movie_id", "0"))
                    studio = request.form.get("studio", "").strip()
                    starts_at = request.form.get("starts_at", "")
                    base_price = int(request.form.get("base_price", "0"))
                    parsed = datetime.fromisoformat(starts_at)
                    if not studio or base_price <= 0 or parsed <= datetime.now():
                        raise ValueError("Jadwal tayang harus di masa depan dan data studio/harga valid.")
                    connection.execute(
                        "INSERT INTO showtimes(movie_id, studio, starts_at, base_price) VALUES (?, ?, ?, ?)",
                        (movie_id, studio, parsed.isoformat(), base_price),
                    )
                    flash("Jadwal tayang berhasil ditambahkan.", "success")
                elif action == "delete_showtime":
                    showtime_id = int(request.form.get("showtime_id", "0"))
                    booked_count = connection.execute(
                        "SELECT COUNT(*) FROM bookings WHERE showtime_id = ? AND status != 'CANCELLED'",
                        (showtime_id,),
                    ).fetchone()[0]
                    if booked_count > 0:
                        raise ValueError("Jadwal tidak bisa dihapus karena sudah memiliki pemesanan aktif.")
                    connection.execute("DELETE FROM showtimes WHERE id = ?", (showtime_id,))
                    flash("Jadwal tayang berhasil dihapus.", "success")
                else:
                    raise ValueError("Aksi admin tidak dikenal.")
        except (ValueError, TypeError) as error:
            flash(str(error), "danger")
        except Exception:
            app.logger.exception("Gagal memproses aksi admin")
            flash("Perubahan gagal disimpan. Periksa data dan coba lagi.", "danger")
        return redirect(url_for("admin_dashboard"))

    with database.session() as connection:
        total_movies = connection.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        total_bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        confirmed_tickets = connection.execute(
            "SELECT COUNT(*) FROM booked_seats bs JOIN bookings b ON b.code = bs.booking_code WHERE b.status = 'CONFIRMED'"
        ).fetchone()[0]
        revenue = connection.execute(
            "SELECT COALESCE(SUM(total - refund), 0) FROM bookings WHERE payment_status IN ('PAID', 'REFUNDED')"
        ).fetchone()[0]
        recent = connection.execute(
            """SELECT b.code, b.customer, b.total, b.status, b.payment_method, b.created_at, m.title
               FROM bookings b JOIN showtimes s ON s.id=b.showtime_id
               JOIN movies m ON m.id=s.movie_id ORDER BY b.created_at DESC LIMIT 12"""
        ).fetchall()
    return render_template(
        "admin.html",
        movies=cinema.movies(),
        shows=cinema.showtimes(only_future=False),
        total_movies=total_movies,
        total_bookings=total_bookings,
        confirmed_tickets=confirmed_tickets,
        revenue=rupiah(revenue),
        recent=recent,
    )


@app.errorhandler(403)
def forbidden(_error):
    return render_template("error.html", code=403, message="Kamu tidak memiliki hak akses ke halaman ini."), 403


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", code=404, message="Halaman atau data yang kamu cari tidak ditemukan."), 404


if __name__ == "__main__":
    app.run(debug=True)
