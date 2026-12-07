"""Pengujian unit dan integrasi untuk layanan pemesanan bioskop."""
import tempfile
import unittest
from pathlib import Path

from database import Database
from models import InvalidPromoError, InvalidSeatError, SeatTakenError
from services.cinema import CinemaService
from services.booking import BookingService


class BookingServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "test.db"
        self.db = Database(db_path)
        self.db.seed()
        self.cinema = CinemaService(self.db)
        with self.db.session() as connection:
            user_id = connection.execute("SELECT id FROM users WHERE email='admin@bioskop.local'").fetchone()[0]
        self.user_id = user_id
        self.booking = BookingService(self.db, self.cinema)
        self.show = self.cinema.showtimes()[0]

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_parse_seats(self):
        self.assertEqual(self.booking.parse_seats(["a1", "A2"]), ["A1", "A2"])

    def test_invalid_seat_rejected(self):
        with self.assertRaises(InvalidSeatError):
            self.booking.parse_seats(["G1"])

    def test_double_booking_rejected(self):
        self.booking.create_booking(self.show.id, self.user_id, "Admin", ["A1"])
        with self.assertRaises(SeatTakenError):
            self.booking.create_booking(self.show.id, self.user_id, "Admin", ["A1"])

    def test_payment_and_cancel_releases_seats(self):
        created = self.booking.create_booking(self.show.id, self.user_id, "Admin", ["B1", "B2"], "HEMAT10")
        self.assertEqual(created.status, "PENDING")
        paid = self.booking.pay(created.code, self.user_id, "ewallet")
        self.assertEqual(paid.status, "CONFIRMED")
        self.assertEqual(paid.payment_status, "PAID")

        refund = self.booking.cancel(created.code, self.user_id)
        self.assertGreater(refund, 0)
        self.assertNotIn("B1", self.cinema.taken_seats(self.show.id))

    def test_invalid_promo_rejected(self):
        with self.assertRaises(InvalidPromoError):
            self.booking.quote(self.show.id, ["A1"], "TIDAKADA")


if __name__ == "__main__":
    unittest.main()
