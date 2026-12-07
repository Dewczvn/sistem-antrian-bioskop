"""Strategi perhitungan diskon menggunakan Protocol dan polymorphism."""
from dataclasses import dataclass
from typing import Protocol

from models import InvalidPromoError


class Promo(Protocol):
    code: str

    def discount(self, subtotal: int, seat_count: int) -> int:
        ...


@dataclass(frozen=True)
class PercentPromo:
    code: str
    percent: int
    max_discount: int

    def discount(self, subtotal: int, seat_count: int) -> int:
        return min(subtotal * self.percent // 100, self.max_discount)


@dataclass(frozen=True)
class GroupPromo:
    code: str
    min_seats: int
    percent: int

    def discount(self, subtotal: int, seat_count: int) -> int:
        if seat_count >= self.min_seats:
            return subtotal * self.percent // 100
        return 0


PROMOS: dict[str, Promo] = {
    promo.code: promo
    for promo in (
        PercentPromo("HEMAT10", 10, 25000),
        PercentPromo("PELAJAR", 15, 30000),
        GroupPromo("RAME", 4, 12),
    )
}


def get_discount(code: str | None, subtotal: int, seat_count: int) -> tuple[int, str | None]:
    if not code:
        return 0, None
    normalized = code.strip().upper()
    promo = PROMOS.get(normalized)
    if promo is None:
        raise InvalidPromoError(f"Kode promo '{normalized}' tidak tersedia.")
    return promo.discount(subtotal, seat_count), normalized
