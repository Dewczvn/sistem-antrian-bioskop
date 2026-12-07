"""Layanan katalog film, jadwal, kursi, dan perhitungan harga."""
from datetime import datetime

from database import Database
from models import Movie, Showtime, SeatType, CinemaError

ROWS = "ABCDEF"
COLS = 10
WEEKEND_SURCHARGE = 0.20


def rupiah(amount: int) -> str:
    return "Rp" + f"{amount:,}".replace(",", ".")


def seat_type_of(seat: str) -> SeatType:
    row = seat[0].upper()
    if row in "ABCD":
        return SeatType.REGULAR
    if row == "E":
        return SeatType.VIP
    return SeatType.SWEETBOX


class CinemaService:
    def __init__(self, db: Database):
        self.db = db

    @staticmethod
    def _row_to_movie(row) -> Movie:
        keys = row.keys()
        return Movie(
            id=row["id"],
            title=row["title"],
            duration=row["duration"],
            rating=row["rating"],
            description=row["description"],
            poster=row["poster"],
            genre=row["genre"] if "genre" in keys and row["genre"] else "Drama",
        )

    @classmethod
    def _row_to_showtime(cls, row) -> Showtime:
        keys = row.keys()
        movie = Movie(
            id=row["movie_id"],
            title=row["title"],
            duration=row["duration"],
            rating=row["rating"],
            description=row["description"],
            poster=row["poster"],
            genre=row["genre"] if "genre" in keys and row["genre"] else "Drama",
        )
        return Showtime(
            id=row["showtime_id"],
            movie=movie,
            studio=row["studio"],
            starts_at=datetime.fromisoformat(row["starts_at"]),
            base_price=row["base_price"],
        )

    def movies(self) -> list[Movie]:
        with self.db.session() as connection:
            rows = connection.execute("SELECT * FROM movies ORDER BY title").fetchall()
        return [self._row_to_movie(row) for row in rows]

    def get_movie(self, movie_id: int) -> Movie:
        with self.db.session() as connection:
            row = connection.execute("SELECT * FROM movies WHERE id = ?", (movie_id,)).fetchone()
        if row is None:
            raise CinemaError("Film tidak ditemukan.")
        return self._row_to_movie(row)

    def _showtime_query(self) -> str:
        return """SELECT s.id AS showtime_id, s.movie_id, s.studio, s.starts_at,
                         s.base_price, m.title, m.duration, m.rating, m.genre,
                         m.description, m.poster
                  FROM showtimes s JOIN movies m ON m.id = s.movie_id"""

    def showtimes(self, only_future: bool = True) -> list[Showtime]:
        query = self._showtime_query() + " ORDER BY s.starts_at"
        with self.db.session() as connection:
            rows = connection.execute(query).fetchall()
        shows = [self._row_to_showtime(row) for row in rows]
        if only_future:
            now = datetime.now()
            shows = [show for show in shows if show.starts_at > now]
        return shows

    def showtimes_for_movie(self, movie_id: int) -> list[Showtime]:
        return [show for show in self.showtimes() if show.movie.id == movie_id]

    def get_showtime(self, showtime_id: int) -> Showtime:
        query = self._showtime_query() + " WHERE s.id = ?"
        with self.db.session() as connection:
            row = connection.execute(query, (showtime_id,)).fetchone()
        if row is None:
            raise CinemaError("Jadwal tayang tidak ditemukan.")
        return self._row_to_showtime(row)

    def taken_seats(self, showtime_id: int) -> set[str]:
        with self.db.session() as connection:
            rows = connection.execute(
                "SELECT seat FROM booked_seats WHERE showtime_id = ?", (showtime_id,)
            ).fetchall()
        return {row["seat"] for row in rows}

    @staticmethod
    def seat_price(showtime: Showtime, seat: str) -> int:
        price = showtime.base_price * seat_type_of(seat).multiplier
        if showtime.is_weekend:
            price *= 1 + WEEKEND_SURCHARGE
        return round(price / 500) * 500

    def seat_prices(self, showtime: Showtime) -> dict[str, int]:
        return {
            "Regular": self.seat_price(showtime, "A1"),
            "VIP": self.seat_price(showtime, "E1"),
            "Sweetbox": self.seat_price(showtime, "F1"),
        }
