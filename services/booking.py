"""Proses pemesanan, pembayaran, riwayat, dan pembatalan tiket."""
import re
import sqlite3
from datetime import datetime, timedelta
from uuid import uuid4

from database import Database
from models import Booking, CinemaError, InvalidSeatError, SeatTakenError, PaymentError
from services.cinema import CinemaService
from services.promo import get_discount
from services.payment import PaymentService


class BookingService:
    def __init__(self, db: Database, cinema: CinemaService, payments: PaymentService | None = None):
        self.db = db
        self.cinema = cinema
        self.payments = payments or PaymentService()

    @staticmethod
    def parse_seats(raw_seats: list[str] | str) -> list[str]:
        if isinstance(raw_seats, str):
            parts = raw_seats.replace(" ", ",").split(",")
        else:
            parts = raw_seats
        seats = [str(seat).strip().upper() for seat in parts if str(seat).strip()]
        if not seats:
            raise InvalidSeatError("Pilih minimal satu kursi.")
        if len(seats) > 8:
            raise InvalidSeatError("Maksimal 8 kursi dalam satu transaksi.")
        if len(set(seats)) != len(seats):
            raise InvalidSeatError("Ada kursi yang dipilih lebih dari satu kali.")
        for seat in seats:
            if not re.fullmatch(r"[A-F](?:[1-9]|10)", seat):
                raise InvalidSeatError(f"Kursi {seat} tidak tersedia. Pilih A1 sampai F10.")
        return seats

    def quote(self, showtime_id: int, seats: list[str], promo_code: str | None = None):
        show = self.cinema.get_showtime(showtime_id)
        subtotal = sum(self.cinema.seat_price(show, seat) for seat in seats)
        discount, normalized_promo = get_discount(promo_code, subtotal, len(seats))
        return subtotal, discount, subtotal - discount, normalized_promo

    def create_booking(self, showtime_id: int, user_id: int, customer: str,
                       raw_seats: list[str] | str, promo_code: str | None = None) -> Booking:
        seats = self.parse_seats(raw_seats)
        show = self.cinema.get_showtime(showtime_id)
        if show.starts_at <= datetime.now():
            raise CinemaError("Pertunjukan sudah dimulai dan tidak dapat dipesan.")
        subtotal, discount, total, normalized_promo = self.quote(showtime_id, seats, promo_code)
        code = "TKT-" + uuid4().hex[:8].upper()

        try:
            with self.db.session() as connection:
                connection.execute("BEGIN IMMEDIATE")
                taken_rows = connection.execute(
                    "SELECT seat FROM booked_seats WHERE showtime_id = ? AND seat IN ({})".format(
                        ",".join("?" for _ in seats)
                    ),
                    (showtime_id, *seats),
                ).fetchall()
                taken = sorted(row["seat"] for row in taken_rows)
                if taken:
                    raise SeatTakenError("Kursi sudah terisi: " + ", ".join(taken))
                connection.execute(
                    """INSERT INTO bookings
                    (code, showtime_id, user_id, customer, subtotal, discount, total,
                     promo, status, payment_status, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 'UNPAID', ?)""",
                    (code, showtime_id, user_id, customer, subtotal, discount, total,
                     normalized_promo, datetime.now().isoformat()),
                )
                connection.executemany(
                    "INSERT INTO booked_seats(showtime_id, seat, booking_code) VALUES (?, ?, ?)",
                    [(showtime_id, seat, code) for seat in seats],
                )
        except sqlite3.IntegrityError as error:
            raise SeatTakenError("Kursi sudah dipesan oleh pengguna lain. Silakan pilih kursi lain.") from error
        return self.get_booking(code)

    @staticmethod
    def _row_to_booking(row, seats: tuple[str, ...]) -> Booking:
        return Booking(
            code=row["code"], showtime_id=row["showtime_id"], user_id=row["user_id"],
            customer=row["customer"], seats=seats, subtotal=row["subtotal"],
            discount=row["discount"], total=row["total"], promo=row["promo"],
            status=row["status"], payment_status=row["payment_status"],
            payment_method=row["payment_method"], refund=row["refund"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def get_booking(self, code: str) -> Booking:
        normalized = code.strip().upper()
        with self.db.session() as connection:
            row = connection.execute("SELECT * FROM bookings WHERE code = ?", (normalized,)).fetchone()
            if row is None:
                raise CinemaError("Kode pemesanan tidak ditemukan.")
            seat_rows = connection.execute(
                "SELECT seat FROM booked_seats WHERE booking_code = ?", (normalized,)
            ).fetchall()
        seats = tuple(sorted((item["seat"] for item in seat_rows), key=lambda item: (item[0], int(item[1:]))))
        return self._row_to_booking(row, seats)

    def get_user_booking(self, code: str, user_id: int, is_admin: bool = False) -> Booking:
        booking = self.get_booking(code)
        if not is_admin and booking.user_id != user_id:
            raise CinemaError("Kamu tidak memiliki akses ke tiket ini.")
        return booking

    def list_for_user(self, user_id: int) -> list[Booking]:
        with self.db.session() as connection:
            rows = connection.execute(
                "SELECT code FROM bookings WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
            ).fetchall()
        return [self.get_booking(row["code"]) for row in rows]

    def pay(self, code: str, user_id: int, method_code: str) -> Booking:
        normalized = code.strip().upper()
        booking = self.get_user_booking(normalized, user_id)
        if booking.status != "PENDING" or booking.payment_status != "UNPAID":
            raise PaymentError("Pemesanan ini tidak menunggu pembayaran.")
        payment = self.payments.process(method_code, booking.total)
        with self.db.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT status, payment_status FROM bookings WHERE code = ?", (normalized,)
            ).fetchone()
            if current is None or current["status"] != "PENDING" or current["payment_status"] != "UNPAID":
                raise PaymentError("Status pemesanan sudah berubah. Muat ulang halaman.")
            connection.execute(
                "UPDATE bookings SET status = 'CONFIRMED', payment_status = 'PAID', payment_method = ? WHERE code = ?",
                (payment.method, normalized),
            )
            connection.execute(
                """INSERT INTO payments(booking_code, method, amount, status, transaction_ref, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (normalized, payment.method, booking.total, payment.status, payment.transaction_ref, datetime.now().isoformat()),
            )
        return self.get_booking(normalized)

    def cancel(self, code: str, user_id: int | None = None, is_admin: bool = False) -> int:
        normalized = code.strip().upper()
        booking = self.get_user_booking(normalized, user_id, is_admin) if user_id is not None else self.get_booking(normalized)
        if booking.status == "CANCELLED":
            raise CinemaError("Pemesanan ini sudah dibatalkan.")
        show = self.cinema.get_showtime(booking.showtime_id)
        now = datetime.now()
        if show.starts_at <= now:
            raise CinemaError("Pertunjukan sudah dimulai, tiket tidak dapat dibatalkan.")
        if booking.payment_status == "PAID":
            refund = booking.total
        else:
            refund = 0
        with self.db.session() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM booked_seats WHERE booking_code = ?", (normalized,)
            )
            connection.execute(
                """UPDATE bookings SET status = 'CANCELLED', refund = ?,
                   payment_status = CASE WHEN payment_status = 'PAID' THEN 'REFUNDED' ELSE payment_status END
                   WHERE code = ?""",
                (refund, normalized),
            )
        return refund
