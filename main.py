"""
Sistem Pemesanan Tiket Bioskop
------------------------------
"""
from __future__ import annotations

import argparse
import sqlite3
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Protocol

# --------------------------------------------------------------------------- #
# Konfigurasi studio & model
# --------------------------------------------------------------------------- #
ROWS = "ABCDEF"
COLS = 10
WEEKEND_SURCHARGE = 0.20
TICKET_DIR = "tiket"  # folder tempat file TXT tiket disimpan


class SeatType(Enum):
    REGULAR = ("Regular", 1.0)
    VIP = ("VIP", 1.5)
    SWEETBOX = ("Sweetbox", 2.4)

    def __init__(self, label: str, multiplier: float):
        self.label = label
        self.multiplier = multiplier


def seat_type_of(seat: str) -> SeatType:
    row = seat[0]
    if row in "ABCD":
        return SeatType.REGULAR
    return SeatType.VIP if row == "E" else SeatType.SWEETBOX


@dataclass(frozen=True)
class Movie:
    id: int
    title: str
    duration: int  # menit
    rating: str


@dataclass(frozen=True)
class Showtime:
    id: int
    movie: Movie
    studio: str
    starts_at: datetime
    base_price: int

    @property
    def is_weekend(self) -> bool:
        return self.starts_at.weekday() >= 5


@dataclass(frozen=True)
class Booking:
    code: str
    showtime_id: int
    customer: str
    seats: tuple[str, ...]
    subtotal: int
    discount: int
    total: int
    promo: str | None
    status: str


# --------------------------------------------------------------------------- #
# Error
# --------------------------------------------------------------------------- #
class CinemaError(Exception):
    pass


class SeatTakenError(CinemaError):
    pass


class InvalidSeatError(CinemaError):
    pass


class InvalidPromoError(CinemaError):
    pass


# --------------------------------------------------------------------------- #
# Promo (Strategy pattern)
# --------------------------------------------------------------------------- #
class Promo(Protocol):
    code: str

    def discount(self, subtotal: int, seat_count: int) -> int: ...


@dataclass
class PercentPromo:
    code: str
    percent: int
    max_discount: int

    def discount(self, subtotal: int, seat_count: int) -> int:
        return min(subtotal * self.percent // 100, self.max_discount)


@dataclass
class GroupPromo:
    code: str
    min_seats: int
    percent: int

    def discount(self, subtotal: int, seat_count: int) -> int:
        return subtotal * self.percent // 100 if seat_count >= self.min_seats else 0


PROMOS: dict[str, Promo] = {
    p.code: p
    for p in (
        PercentPromo("HEMAT10", 10, 25_000),
        PercentPromo("PELAJAR", 15, 30_000),
        GroupPromo("RAME", 4, 12),
    )
}


# --------------------------------------------------------------------------- #
# Database
# --------------------------------------------------------------------------- #
SCHEMA = """
CREATE TABLE IF NOT EXISTS movies(
    id INTEGER PRIMARY KEY, title TEXT NOT NULL,
    duration INTEGER NOT NULL, rating TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS showtimes(
    id INTEGER PRIMARY KEY, movie_id INTEGER NOT NULL REFERENCES movies(id),
    studio TEXT NOT NULL, starts_at TEXT NOT NULL, base_price INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bookings(
    code TEXT PRIMARY KEY, showtime_id INTEGER NOT NULL REFERENCES showtimes(id),
    customer TEXT NOT NULL, subtotal INTEGER NOT NULL, discount INTEGER NOT NULL,
    total INTEGER NOT NULL, promo TEXT, status TEXT NOT NULL DEFAULT 'ACTIVE',
    refund INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS booked_seats(
    showtime_id INTEGER NOT NULL, seat TEXT NOT NULL,
    booking_code TEXT NOT NULL REFERENCES bookings(code),
    PRIMARY KEY (showtime_id, seat));   -- mencegah double booking
"""


class Database:
    def __init__(self, path: str = "bioskop.db"):
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def seed(self) -> None:
        if self.conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]:
            return
        movies = [
            (1, "Samudra Terakhir", 128, "13+"),
            (2, "Jakarta Midnight", 112, "17+"),
            (3, "Petualangan Si Kancil", 95, "SU"),
        ]
        base = datetime.now().replace(minute=0, second=0, microsecond=0)
        shows = []
        sid = 1
        for day in range(3):
            for movie_id, hour, studio, price in (
                (1, 13, "Studio 1", 50_000),
                (2, 19, "Studio 2", 55_000),
                (3, 10, "Studio 3", 40_000),
            ):
                start = (base + timedelta(days=day)).replace(hour=hour)
                shows.append((sid, movie_id, studio, start.isoformat(), price))
                sid += 1
        with self.conn:
            self.conn.executemany("INSERT INTO movies VALUES (?,?,?,?)", movies)
            self.conn.executemany("INSERT INTO showtimes VALUES (?,?,?,?,?)", shows)


# --------------------------------------------------------------------------- #
# Layanan bisnis
# --------------------------------------------------------------------------- #
def rupiah(n: int) -> str:
    return "Rp" + f"{n:,}".replace(",", ".")


class CinemaService:
    def __init__(self, db: Database):
        self.db = db

    # ---- query ----------------------------------------------------------- #
    def movies(self) -> list[Movie]:
        rows = self.db.conn.execute("SELECT * FROM movies").fetchall()
        return [Movie(**dict(r)) for r in rows]

    def showtimes(self, only_future: bool = True) -> list[Showtime]:
        rows = self.db.conn.execute(
            """SELECT s.*, m.title, m.duration, m.rating FROM showtimes s
               JOIN movies m ON m.id = s.movie_id ORDER BY s.starts_at"""
        ).fetchall()
        result = [self._row_to_showtime(r) for r in rows]
        if only_future:
            result = [s for s in result if s.starts_at > datetime.now()]
        return result

    def get_showtime(self, showtime_id: int) -> Showtime:
        r = self.db.conn.execute(
            """SELECT s.*, m.title, m.duration, m.rating FROM showtimes s
               JOIN movies m ON m.id = s.movie_id WHERE s.id = ?""",
            (showtime_id,),
        ).fetchone()
        if not r:
            raise CinemaError(f"Jadwal #{showtime_id} tidak ditemukan.")
        return self._row_to_showtime(r)

    @staticmethod
    def _row_to_showtime(r: sqlite3.Row) -> Showtime:
        movie = Movie(r["movie_id"], r["title"], r["duration"], r["rating"])
        return Showtime(r["id"], movie, r["studio"],
                        datetime.fromisoformat(r["starts_at"]), r["base_price"])

    def taken_seats(self, showtime_id: int) -> set[str]:
        rows = self.db.conn.execute(
            "SELECT seat FROM booked_seats WHERE showtime_id = ?", (showtime_id,)
        ).fetchall()
        return {r["seat"] for r in rows}

    def get_booking(self, code: str) -> Booking:
        """Ambil booking berdasarkan kode (dipakai untuk menyimpan ulang tiket)."""
        row = self.db.conn.execute(
            "SELECT * FROM bookings WHERE code = ?", (code.strip().upper(),)).fetchone()
        if not row:
            raise CinemaError("Kode booking tidak ditemukan.")
        seat_rows = self.db.conn.execute(
            "SELECT seat FROM booked_seats WHERE booking_code = ?", (row["code"],)
        ).fetchall()
        seats = sorted((r["seat"] for r in seat_rows), key=lambda s: (s[0], int(s[1:])))
        return Booking(row["code"], row["showtime_id"], row["customer"], tuple(seats),
                       row["subtotal"], row["discount"], row["total"], row["promo"],
                       row["status"])

    # ---- harga ----------------------------------------------------------- #
    @staticmethod
    def seat_price(show: Showtime, seat: str) -> int:
        price = show.base_price * seat_type_of(seat).multiplier
        if show.is_weekend:
            price *= 1 + WEEKEND_SURCHARGE
        return round(price / 500) * 500  # dibulatkan ke Rp500

    def quote(self, show: Showtime, seats: list[str], promo_code: str | None):
        subtotal = sum(self.seat_price(show, s) for s in seats)
        discount, promo = 0, None
        if promo_code:
            promo = PROMOS.get(promo_code.upper())
            if not promo:
                raise InvalidPromoError(f"Kode promo '{promo_code}' tidak valid.")
            discount = promo.discount(subtotal, len(seats))
        return subtotal, discount, subtotal - discount

    # ---- validasi kursi -------------------------------------------------- #
    @staticmethod
    def parse_seats(raw: str) -> list[str]:
        seats = [s.strip().upper() for s in raw.replace(" ", ",").split(",") if s.strip()]
        if not seats:
            raise InvalidSeatError("Pilih minimal 1 kursi.")
        if len(set(seats)) != len(seats):
            raise InvalidSeatError("Ada kursi yang dipilih dua kali.")
        if len(seats) > 8:
            raise InvalidSeatError("Maksimal 8 kursi per transaksi.")
        for s in seats:
            if not (s[0] in ROWS and s[1:].isdigit() and 1 <= int(s[1:]) <= COLS):
                raise InvalidSeatError(f"Kursi '{s}' tidak ada (A1-{ROWS[-1]}{COLS}).")
        return seats

    # ---- transaksi ------------------------------------------------------- #
    def book(self, showtime_id: int, customer: str, seats: list[str],
             promo_code: str | None = None) -> Booking:
        show = self.get_showtime(showtime_id)
        if show.starts_at <= datetime.now():
            raise CinemaError("Pertunjukan sudah dimulai.")
        subtotal, discount, total = self.quote(show, seats, promo_code)
        code = "TKT-" + uuid.uuid4().hex[:8].upper()
        try:
            with self.db.conn:  # atomik: commit sukses / rollback jika gagal
                self.db.conn.execute(
                    """INSERT INTO bookings(code, showtime_id, customer, subtotal,
                       discount, total, promo, created_at) VALUES (?,?,?,?,?,?,?,?)""",
                    (code, showtime_id, customer, subtotal, discount, total,
                     promo_code.upper() if promo_code else None,
                     datetime.now().isoformat()),
                )
                self.db.conn.executemany(
                    "INSERT INTO booked_seats VALUES (?,?,?)",
                    [(showtime_id, s, code) for s in seats],
                )
        except sqlite3.IntegrityError:
            taken = sorted(set(seats) & self.taken_seats(showtime_id))
            raise SeatTakenError(f"Kursi sudah terisi: {', '.join(taken)}") from None
        return Booking(code, showtime_id, customer, tuple(seats), subtotal,
                       discount, total, promo_code, "ACTIVE")

    def cancel(self, code: str) -> int:
        """Batalkan booking. Refund 100% jika >=2 jam sebelum tayang, selain itu 50%."""
        row = self.db.conn.execute(
            "SELECT * FROM bookings WHERE code = ?", (code.upper(),)).fetchone()
        if not row:
            raise CinemaError("Kode booking tidak ditemukan.")
        if row["status"] != "ACTIVE":
            raise CinemaError("Booking ini sudah dibatalkan.")
        show = self.get_showtime(row["showtime_id"])
        if show.starts_at <= datetime.now():
            raise CinemaError("Pertunjukan sudah dimulai, tidak bisa dibatalkan.")
        full = show.starts_at - datetime.now() >= timedelta(hours=2)
        refund = row["total"] if full else row["total"] // 2
        with self.db.conn:
            self.db.conn.execute("DELETE FROM booked_seats WHERE booking_code = ?",
                                 (row["code"],))
            self.db.conn.execute(
                "UPDATE bookings SET status='CANCELLED', refund=? WHERE code=?",
                (refund, row["code"]))
        return refund

    def revenue_report(self) -> list[tuple[str, int, int]]:
        rows = self.db.conn.execute(
            """SELECT m.title, COUNT(DISTINCT b.code) AS trx,
                      COALESCE(SUM(b.total - b.refund), 0) AS revenue
               FROM movies m
               LEFT JOIN showtimes s ON s.movie_id = m.id
               LEFT JOIN bookings b ON b.showtime_id = s.id
               GROUP BY m.id ORDER BY revenue DESC""").fetchall()
        return [(r["title"], r["trx"], r["revenue"]) for r in rows]


# --------------------------------------------------------------------------- #
# Tampilan (CLI)
# --------------------------------------------------------------------------- #
def render_seat_map(service: CinemaService, show: Showtime) -> str:
    taken = service.taken_seats(show.id)
    lines = [f"\n  {show.movie.title} | {show.studio} | "
             f"{show.starts_at:%a %d %b %H:%M}",
             "  " + " " * 3 + "".join(f"{c:>4}" for c in range(1, COLS + 1)),
             "  " + " " * 3 + "-" * (COLS * 4 + 1) + "  [ L A Y A R ]"]
    for row in ROWS:
        cells = "".join(f"{'XX' if f'{row}{c}' in taken else f'{row}{c}':>4}"
                        for c in range(1, COLS + 1))
        lines.append(f"  {row} |{cells}   {seat_type_of(row + '1').label}")
    lines.append("  (XX = terisi)")
    prices = {t.label: service.seat_price(show, {"Regular": "A1", "VIP": "E1",
                                                 "Sweetbox": "F1"}[t.label])
              for t in SeatType}
    lines.append("  Harga: " + " | ".join(f"{k} {rupiah(v)}" for k, v in prices.items()))
    if show.is_weekend:
        lines.append(f"  * Akhir pekan: +{int(WEEKEND_SURCHARGE * 100)}%")
    return "\n".join(lines)


def build_receipt(service: CinemaService, b: Booking) -> str:
    """Susun teks tiket (dipakai untuk layar dan untuk file TXT)."""
    show = service.get_showtime(b.showtime_id)
    lines = [
        "=" * 42,
        "TIKET BIOSKOP".center(42),
        "=" * 42,
        f" Kode    : {b.code}",
        f" Nama    : {b.customer}",
        f" Film    : {show.movie.title} ({show.movie.rating})",
        f" Jadwal  : {show.starts_at:%A, %d %b %Y %H:%M} - {show.studio}",
        f" Kursi   : {', '.join(b.seats)}",
    ]
    for s in b.seats:
        lines.append(f"   {s:<4}{seat_type_of(s).label:<10}"
                     f"{rupiah(service.seat_price(show, s)):>14}")
    lines.append("-" * 42)
    lines.append(f" Subtotal: {rupiah(b.subtotal):>30}")
    if b.discount:
        lines.append(f" Diskon ({b.promo}): {'-' + rupiah(b.discount):>23}")
    lines.append(f" TOTAL   : {rupiah(b.total):>30}")
    lines.append("=" * 42)
    return "\n".join(lines)


def print_receipt(service: CinemaService, b: Booking) -> None:
    print("\n" + build_receipt(service, b))


# --------------------------------------------------------------------------- #
# Simpan tiket ke TXT
# --------------------------------------------------------------------------- #
def save_ticket_txt(service: CinemaService, b: Booking,
                    folder: str = TICKET_DIR) -> Path:
    """Simpan tiket ke <folder>/<KODE>.txt dan kembalikan path absolutnya.

    File memakai encoding UTF-8 dan akhir baris CRLF (\\r\\n) supaya tampil
    rapi di Notepad semua versi Windows.
    """
    if b.status != "ACTIVE":
        raise CinemaError("Tiket yang sudah dibatalkan tidak bisa disimpan.")
    out_dir = Path(folder)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{b.code}.txt"

    footer = [
        "",
        " Tunjukkan kode tiket ini di loket / pintu studio.",
        " Harap hadir 15 menit sebelum film dimulai.",
        f" Dicetak : {datetime.now():%d %b %Y %H:%M}",
    ]
    text = build_receipt(service, b) + "\n" + "\n".join(footer) + "\n"
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(text)
    return path.resolve()


def open_in_notepad(path: Path) -> bool:
    """Buka file di Notepad (hanya di Windows). Return True jika berhasil."""
    if sys.platform != "win32":
        return False
    try:
        subprocess.Popen(["notepad.exe", str(path)])
        return True
    except OSError:
        return False


def offer_save_ticket(service: CinemaService, b: Booking) -> None:
    """Tawarkan penyimpanan tiket ke TXT setelah pemesanan berhasil."""
    if input("Simpan tiket ke file TXT? (y/n): ").strip().lower() != "y":
        return
    path = save_ticket_txt(service, b)
    print(f"Tiket tersimpan: {path}")
    if sys.platform == "win32":
        if input("Buka di Notepad? (y/n): ").strip().lower() == "y":
            if not open_in_notepad(path):
                print("! Notepad tidak bisa dibuka, buka file secara manual.")


def list_showtimes(service: CinemaService) -> list[Showtime]:
    shows = service.showtimes()
    print("\nJADWAL TAYANG")
    for s in shows:
        free = ROWS.__len__() * COLS - len(service.taken_seats(s.id))
        print(f" [{s.id:>2}] {s.starts_at:%a %d/%m %H:%M}  {s.movie.title:<24} "
              f"{s.studio}  ({s.movie.rating}, {s.movie.duration}m)  sisa {free} kursi")
    return shows


def menu(service: CinemaService) -> None:
    actions = """
=== BIOSKOP ===
1. Lihat jadwal       4. Laporan pendapatan
2. Pesan tiket        5. Daftar kode promo
3. Batalkan tiket     6. Simpan tiket ke TXT
4. Keluar"""
    while True:
        print(actions)
        choice = input("Pilih: ").strip()
        try:
            if choice == "1":
                list_showtimes(service)
            elif choice == "2":
                list_showtimes(service)
                show = service.get_showtime(int(input("ID jadwal: ")))
                print(render_seat_map(service, show))
                seats = service.parse_seats(input("Kursi (mis. A1,A2): "))
                name = input("Nama pemesan: ").strip() or "Tamu"
                promo = input("Kode promo (kosongkan jika tidak ada): ").strip() or None
                sub, disc, total = service.quote(show, seats, promo)
                print(f"Subtotal {rupiah(sub)} | Diskon {rupiah(disc)} | Total {rupiah(total)}")
                if input("Konfirmasi? (y/n): ").lower() == "y":
                    booking = service.book(show.id, name, seats, promo)
                    print_receipt(service, booking)
                    offer_save_ticket(service, booking)
            elif choice == "3":
                refund = service.cancel(input("Kode booking: "))
                print(f"Dibatalkan. Refund: {rupiah(refund)}")
            elif choice == "4":
                print("\nLAPORAN PENDAPATAN")
                for title, trx, rev in service.revenue_report():
                    print(f" {title:<26}{trx:>3} trx {rupiah(rev):>14}")
            elif choice == "5":
                for p in PROMOS.values():
                    print(f" {p.code}: {p}")
            elif choice == "6":
                booking = service.get_booking(input("Kode booking: "))
                path = save_ticket_txt(service, booking)
                print(f"Tiket tersimpan: {path}")
                if sys.platform == "win32":
                    if input("Buka di Notepad? (y/n): ").strip().lower() == "y":
                        open_in_notepad(path)
            elif choice == "0":
                break
        except (CinemaError, ValueError, OSError) as e:
            print(f"! {e}")


def demo(service: CinemaService) -> None:
    shows = service.showtimes()
    show = shows[0]
    print(render_seat_map(service, show))
    b1 = service.book(show.id, "Budi", ["E5", "E6"], "HEMAT10")
    print_receipt(service, b1)
    try:
        service.book(show.id, "Siti", ["E6", "E7"])
    except SeatTakenError as e:
        print("\nDouble booking ditolak ->", e)
    b2 = service.book(show.id, "Siti", ["A1", "A2", "A3", "A4"], "RAME")
    print_receipt(service, b2)
    print("\nTiket Siti disimpan ke:", save_ticket_txt(service, b2))
    print("\nRefund pembatalan Budi:", rupiah(service.cancel(b1.code)))
    print(render_seat_map(service, show))
    print("\nLaporan:", service.revenue_report())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="jalankan skenario otomatis")
    args = ap.parse_args()
    database = Database(":memory:" if args.demo else "bioskop.db")
    database.seed()
    svc = CinemaService(database)
    demo(svc) if args.demo else menu(svc)