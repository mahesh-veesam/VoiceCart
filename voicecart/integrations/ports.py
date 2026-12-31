"""Replaceable service contracts for catalog, payment, and speech providers."""

from typing import Protocol

from voicecart.domain.models import Language, Product, Transcript


class CatalogPort(Protocol):
    def list_products(self) -> list[Product]: ...

    def search(self, query: str) -> list[Product]: ...

    def get(self, product_id: str) -> Product | None: ...


class PaymentProviderPort(Protocol):
    def authorize(self, quote_id: str, amount_inr: int, method: str) -> tuple[bool, str]: ...

    def capture(self, authorization_id: str) -> bool: ...

    def void(self, authorization_id: str) -> None: ...


class SpeechToTextPort(Protocol):
    def transcribe(self, audio_bytes: bytes, language: Language) -> Transcript: ...


class TextToSpeechPort(Protocol):
    def synthesize(self, text: str, language: Language) -> bytes: ...
