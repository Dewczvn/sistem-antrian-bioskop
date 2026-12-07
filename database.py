"""Pengaturan koneksi dan struktur database SQLite."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'CUSTOMER',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS movies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    duration INTEGER NOT NULL,
    rating TEXT NOT NULL,
    genre TEXT NOT NULL DEFAULT 'Drama',
    description TEXT NOT NULL DEFAULT '',
    poster TEXT
);

CREATE TABLE IF NOT EXISTS showtimes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE CASCADE,
    studio TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    base_price INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    code TEXT PRIMARY KEY,
    showtime_id INTEGER NOT NULL REFERENCES showtimes(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    customer TEXT NOT NULL,
    subtotal INTEGER NOT NULL,
    discount INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL,
    promo TEXT,
    status TEXT NOT NULL DEFAULT 'PENDING',
    payment_status TEXT NOT NULL DEFAULT 'UNPAID',
    payment_method TEXT,
    refund INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS booked_seats (
    showtime_id INTEGER NOT NULL REFERENCES showtimes(id),
    seat TEXT NOT NULL,
    booking_code TEXT NOT NULL REFERENCES bookings(code) ON DELETE CASCADE,
    PRIMARY KEY (showtime_id, seat)
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_code TEXT NOT NULL REFERENCES bookings(code),
    method TEXT NOT NULL,
    amount INTEGER NOT NULL,
    status TEXT NOT NULL,
    transaction_ref TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Database:
    """Membuka koneksi SQLite dan menyiapkan tabel aplikasi."""

    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else Path(__file__).resolve().parent / "bioskop.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 15000")
        return connection

    @contextmanager
    def session(self):
        connection = self.connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.session() as connection:
            connection.executescript(SCHEMA)
            cols = [row["name"] for row in connection.execute("PRAGMA table_info(movies)").fetchall()]
            if "genre" not in cols:
                connection.execute("ALTER TABLE movies ADD COLUMN genre TEXT NOT NULL DEFAULT 'Drama'")

    def seed(self) -> None:
        """Memasukkan film yang sedang tayang dan akun admin demo."""
        catalog = [
            {
                "title": "3726 MDPL",
                "duration": 94,
                "rating": "13+",
                "genre": "Drama · Romansa",
                "description": "Kisah perjuangan Rangga dan Andini menaklukkan jalur pendakian Gunung Rinjani sembari merajut kembali kenangan, ambisi, dan janji di ketinggian 3.726 meter.",
                "poster": "https://lsf.go.id/storage/app/resources/resize/300_450_0_0_crop/img_417088d12b5c9c3ea72a06266fb99276.jpeg",
                "price": 45000,
            },
            {
                "title": "Hajatan Setan",
                "duration": 99,
                "rating": "17+",
                "genre": "Horor · Misteri",
                "description": "Tradisi hajatan pasar malam di Desa Arjosuro berubah menjadi teror mencekam ketika pantangan leluhur dilanggar dan pintu gerbang gaib terbuka.",
                "poster": "https://nos.jkt-1.neo.id/media.cinema21.co.id/movie-images/16HSEN.jpg",
                "price": 45000,
            },
            {
                "title": "Your Name",
                "duration": 106,
                "rating": "13+",
                "genre": "Animasi · Fantasi",
                "description": "Mitsuha di pedesaan Itomori dan Taki di Tokyo mendadak saling bertukar tubuh dalam mimpi, menuntun mereka melintasi batas waktu demi mencegah bencana besar.",
                "poster": "https://lsf.go.id/storage/app/resources/resize/300_450_0_0_crop/img_c0947afabd7eb31ebca83fa36d40c7a2.png",
                "price": 40000,
            },
            {
                "title": "Ghost Soldier",
                "duration": 90,
                "rating": "13+",
                "genre": "Aksi · Thriller",
                "description": "Seorang mantan operator pasukan khusus terpaksa kembali mengangkat senjata untuk melindungi warga desa terpencil dari sindikat bersenjata.",
                "poster": "https://lsf.go.id/storage/app/resources/resize/300_450_0_0_crop/img_4a1895c13b3b8d2d512a74244b3c10ad.jpg",
                "price": 45000,
            },
            {
                "title": "Violent Night 2",
                "duration": 110,
                "rating": "17+",
                "genre": "Aksi · Komedi Gelap",
                "description": "Malam Natal kembali kacau ketika Santa Claus harus berhadapan dengan kelompok tentara bayaran elite yang menyandera sebuah pusat perbelanjaan.",
                "poster": "https://lsf.go.id/storage/app/resources/resize/300_450_0_0_crop/img_5748c47da6b7b5310fb9c0f64b7ddfbd.jpeg",
                "price": 50000,
            },
            {
                "title": "Asterix: The Kingdom of Nubia",
                "duration": 86,
                "rating": "SU",
                "genre": "Animasi · Petualangan",
                "description": "Asterix dan Obelix menempuh perjalanan jauh menuju Kerajaan Nubia demi mencari bahan langka penawar ramuan ajaib desa Galia.",
                "poster": "https://lsf.go.id/storage/app/resources/resize/300_450_0_0_crop/img_d10c5479611968d023ab5c446639f951.jpg",
                "price": 40000,
            },
        ]

        legacy_titles = {
            "3726 MDPL": "Samudra Terakhir",
            "Hajatan Setan": "Jakarta Midnight",
            "Your Name": "Petualangan Si Kancil",
        }
        now = datetime.now()
        with self.session() as connection:
            movie_ids = {}
            for item in catalog:
                row = connection.execute(
                    "SELECT id FROM movies WHERE title = ?", (item["title"],)
                ).fetchone()
                if row is None and item["title"] in legacy_titles:
                    row = connection.execute(
                        "SELECT id FROM movies WHERE title = ?",
                        (legacy_titles[item["title"]],),
                    ).fetchone()

                if row:
                    movie_id = row["id"]
                    connection.execute(
                        """UPDATE movies
                           SET title = ?, duration = ?, rating = ?, genre = ?, description = ?, poster = ?
                           WHERE id = ?""",
                        (item["title"], item["duration"], item["rating"], item["genre"],
                         item["description"], item["poster"], movie_id),
                    )
                else:
                    cursor = connection.execute(
                        """INSERT INTO movies(title, duration, rating, genre, description, poster)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (item["title"], item["duration"], item["rating"], item["genre"],
                         item["description"], item["poster"]),
                    )
                    movie_id = cursor.lastrowid
                movie_ids[item["title"]] = movie_id

            admin = connection.execute(
                "SELECT id FROM users WHERE email = ?", ("admin@bioskop.local",)
            ).fetchone()
            if not admin:
                connection.execute(
                    """INSERT INTO users(name, email, password_hash, role, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    ("Administrator", "admin@bioskop.local",
                     generate_password_hash("admin123"), "ADMIN", now.isoformat()),
                )

            schedule_plan = [
                ([(13, 15), (16, 30), (19, 45)], "Studio 1 · Dolby Atmos"),
                ([(14, 0), (19, 15), (21, 30)], "Studio 2 · Regular"),
                ([(11, 30), (15, 0), (18, 30)], "Studio 3 · Regular"),
                ([(13, 45), (17, 15), (20, 30)], "Studio 1 · Dolby Atmos"),
                ([(16, 0), (19, 30), (22, 0)], "Studio 2 · Premiere"),
                ([(10, 30), (13, 0), (16, 15)], "Studio 3 · Regular"),
            ]
            for index, item in enumerate(catalog):
                movie_id = movie_ids[item["title"]]
                has_future = connection.execute(
                    "SELECT 1 FROM showtimes WHERE movie_id = ? AND starts_at > ? LIMIT 1",
                    (movie_id, now.isoformat()),
                ).fetchone()
                if has_future:
                    continue

                slots, studio = schedule_plan[index]
                for day_offset in range(4):
                    show_date = now.date() + timedelta(days=day_offset)
                    for hr, mn in slots:
                        starts_at = datetime.combine(show_date, time(hour=hr, minute=mn))
                        if starts_at <= now:
                            continue
                        connection.execute(
                            """INSERT INTO showtimes(movie_id, studio, starts_at, base_price)
                               SELECT ?, ?, ?, ?
                               WHERE NOT EXISTS (
                                   SELECT 1 FROM showtimes
                                   WHERE movie_id = ? AND studio = ? AND starts_at = ?
                               )""",
                            (movie_id, studio, starts_at.isoformat(), item["price"],
                             movie_id, studio, starts_at.isoformat()),
                        )
