"""Payment adapter for demos; no card or bank data is collected."""

import os


class MockPaymentProvider:
    def authorize(self, quote_id: str, amount_inr: int, method: str) -> tuple[bool, str]:
        """Return a deterministic configurable result for demonstrations."""
        result = os.getenv("VOICECART_MOCK_PAYMENT_RESULT", "approved").strip().lower()
        if result == "declined":
            return False, "Payment was declined. No money was charged."
        if result not in {"approved", "declined"}:
            return False, "The payment could not be processed. No money was charged."
        return True, f"mock-auth-{quote_id}"

    def capture(self, authorization_id: str) -> bool:
        return os.getenv("VOICECART_MOCK_CAPTURE_RESULT", "approved").strip().lower() != "failed"

    def void(self, authorization_id: str) -> None:
        return None
