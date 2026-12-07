"""Model data dan tipe khusus untuk aplikasi bioskop."""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


class SeatType(Enum):
    REGULAR = ("Regular", 1.0)
    VIP = ("VIP", 1.5)
    SWEETBOX = ("Sweetbox", 2.4)

    def __init__(self, label: str, multiplier: float):
        self.label = label
        self.multiplier = multiplier


class BookingStatus(str, Enum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"


class PaymentStatus(str, Enum):
    UNPAID = "UNPAID"
    PAID = "PAID"
    REFUNDED = "REFUNDED"


class UserRole(str, Enum):
    CUSTOMER = "CUSTOMER"
    ADMIN = "ADMIN"


@dataclass(frozen=True)
class Movie:
    id: int
    title: str
    duration: int
    rating: str
    description: str = ""
    poster: str | None = None
    genre: str = "Drama"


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
    user_id: int
    customer: str
    seats: tuple[str, ...]
    subtotal: int
    discount: int
    total: int
    promo: str | None
    status: str
    payment_status: str
    payment_method: str | None
    refund: int
    created_at: datetime


@dataclass(frozen=True)
class PaymentResult:
    method: str
    transaction_ref: str
    status: str


class CinemaError(Exception):
    """Kesalahan umum pada proses bioskop."""


class InvalidSeatError(CinemaError):
    pass


class SeatTakenError(CinemaError):
    pass


class InvalidPromoError(CinemaError):
    pass


class AuthenticationError(CinemaError):
    pass


class PaymentError(CinemaError):
    pass
