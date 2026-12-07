"""Simulasi pembayaran dengan strategi metode pembayaran yang berbeda."""
from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from models import PaymentError, PaymentResult


class PaymentMethod(Protocol):
    name: str

    def pay(self, amount: int) -> PaymentResult:
        ...


@dataclass(frozen=True)
class EWalletPayment:
    name: str = "QRIS / E-Wallet"

    def pay(self, amount: int) -> PaymentResult:
        if amount <= 0:
            raise PaymentError("Nominal pembayaran tidak valid.")
        return PaymentResult(self.name, "EW-" + uuid4().hex[:10].upper(), "PAID")


@dataclass(frozen=True)
class BankTransferPayment:
    name: str = "Transfer Bank"

    def pay(self, amount: int) -> PaymentResult:
        if amount <= 0:
            raise PaymentError("Nominal pembayaran tidak valid.")
        return PaymentResult(self.name, "TR-" + uuid4().hex[:10].upper(), "PAID")


@dataclass(frozen=True)
class VirtualAccountPayment:
    name: str = "Virtual Account"

    def pay(self, amount: int) -> PaymentResult:
        if amount <= 0:
            raise PaymentError("Nominal pembayaran tidak valid.")
        return PaymentResult(self.name, "VA-" + uuid4().hex[:10].upper(), "PAID")


class PaymentService:
    """Memilih strategi pembayaran tanpa mengubah alur pemesanan."""

    def __init__(self):
        self.methods: dict[str, PaymentMethod] = {
            "ewallet": EWalletPayment(),
            "bank": BankTransferPayment(),
            "va": VirtualAccountPayment(),
        }

    def process(self, method_code: str, amount: int) -> PaymentResult:
        method = self.methods.get(method_code)
        if method is None:
            raise PaymentError("Metode pembayaran tidak dikenal.")
        return method.pay(amount)
