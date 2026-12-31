"""Mock quote, reservation, order, and return rules."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from uuid import uuid4

from voicecart.integrations.fake_product_api import FakeDatasetCatalog
from voicecart.integrations.ports import CatalogPort, PaymentProviderPort
from voicecart.repositories.ports import CommerceRepository


DEFAULT_DELIVERY_DAYS = 5


class InsufficientStockError(ValueError):
    """Stock is unknown or insufficient for a new reservation."""


@dataclass(frozen=True)
class ReturnCheck:
    order: dict | None
    eligible: bool = False
    existing_return_id: str | None = None


class CommerceService:
    def __init__(self, repository: CommerceRepository, catalog: CatalogPort | None = None):
        self.repository = repository
        self.catalog = catalog or FakeDatasetCatalog()

    def create_quote(self, user_id: str, product_id: str, quantity: int, address: str, payment_method: str) -> dict:
        product = self.catalog.get(product_id)
        if not product:
            raise ValueError("That product is not in the VoiceCart catalog.")
        if quantity < 1 or quantity > 20:
            raise ValueError("Quantity must be between 1 and 20.")
        if product.stock is None:
            raise InsufficientStockError("Stock information is not available for this product.")
        if not address.strip():
            raise ValueError("Set a delivery address in the sidebar before ordering.")
        quote_id = f"VQ-{uuid4().hex[:12].upper()}"
        key = uuid4().hex
        quote = {
            "quote_id": quote_id,
            "user_id": user_id,
            "product_id": product_id,
            "product_name": product.name,
            "quantity": quantity,
            "unit_price_inr": product.price_inr,
            "total_inr": product.price_inr * quantity,
            "address": address.strip(),
            "payment_method": payment_method,
            "status": "reserved",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
        }
        if not self.repository.save_quote(quote, key, stock=product.stock):
            raise InsufficientStockError("There is not enough stock for that quantity.")
        quote["idempotency_key"] = key
        return quote

    def confirm_quote(self, quote_id: str, user_id: str, payment_provider: PaymentProviderPort) -> tuple[dict | None, str]:
        quote = self.repository.get_quote(quote_id, user_id)
        if not quote or quote["status"] != "reserved":
            return None, "That quote is no longer active. Please start checkout again."
        if datetime.fromisoformat(quote["expires_at"]) <= datetime.now(timezone.utc):
            self.repository.transition_quote(quote_id, user_id, "reserved", "expired")
            return None, "The quote expired. Please check the current price and stock again."

        product = self.catalog.get(quote["product_id"])
        quote["product_name"] = product.name if product else quote["product_id"]
        quote["delivery_days"] = (
            product.delivery_days if product and product.delivery_days is not None
            else DEFAULT_DELIVERY_DAYS
        )

        if not self.repository.claim_quote(quote_id, user_id):
            return None, "That quote is no longer active. Please start checkout again."

        # Do not hold a database lock across external payment calls. An interrupted
        # call has an unknown outcome, so it must never be automatically replayed.
        try:
            approved, authorization_id = payment_provider.authorize(
                quote_id, quote["total_inr"], quote["payment_method"],
            )
        except Exception:
            self.repository.transition_quote(quote_id, user_id, "processing", "recovery_required")
            raise
        if not approved:
            self.repository.transition_quote(quote_id, user_id, "processing", "released")
            return None, authorization_id

        try:
            if os.getenv("VOICECART_MOCK_ORDER_RESULT", "created").strip().lower() == "failed":
                raise RuntimeError("Simulated order failure.")
            order = self.repository.create_order(quote, quote["idempotency_key"])
            if order.get("status") != "payment_pending":
                raise RuntimeError("Unexpected payment state.")
        except Exception:
            try:
                payment_provider.void(authorization_id)
            finally:
                self.repository.transition_quote(quote_id, user_id, "processing", "released")
            return None, "Order creation failed. The authorization was voided and stock released."

        try:
            captured = payment_provider.capture(authorization_id)
        except Exception:
            self.repository.finalize_payment(order, "unknown")
            raise
        if not captured:
            try:
                payment_provider.void(authorization_id)
            finally:
                self.repository.finalize_payment(order, "failed")
            return None, "Payment could not be completed. The authorization was voided. Please contact VoiceCart support."
        return self.repository.finalize_payment(order, "captured"), ""

    def release_quote(self, quote_id: str, user_id: str) -> None:
        self.repository.transition_quote(quote_id, user_id, "reserved", "released")

    def check_return(self, user_id: str, order_id: str | None) -> ReturnCheck:
        order = self.repository.get_order(order_id, user_id) if order_id else next(iter(self.repository.list_orders(user_id)), None)
        if not order or order["status"] != "confirmed":
            return ReturnCheck(order)
        if order["delivery_status"] not in {"delivered", "return window open"}:
            return ReturnCheck(order)
        existing = self.repository.get_return_for_order(order["order_id"], user_id)
        if existing:
            return ReturnCheck(order, existing_return_id=existing["return_id"])
        return ReturnCheck(order, eligible=True)

    def create_return(self, user_id: str, order_id: str) -> dict | None:
        check = self.check_return(user_id, order_id)
        if not check.eligible or not check.order:
            return None
        return self.repository.create_return(check.order, f"return-{order_id.lower()}")
