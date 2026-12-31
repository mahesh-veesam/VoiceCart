"""Domain types shared by the application services and adapters."""

from dataclasses import asdict, dataclass
from typing import Any, Literal


Language = Literal["en", "te", "hi"]
IntentName = Literal["search", "compare", "recommend", "purchase", "track", "delete_order", "return", "feedback", "clarify", "cancel", "confirm"]


@dataclass(frozen=True)
class Product:
    product_id: str
    name: str
    name_te: str
    category: str
    price_inr: float
    rating: float | None
    stock: int | None
    delivery_days: int | None
    description: str
    source: str = "VoiceCart catalog"
    url: str = ""
    availability: str | None = None
    name_hi: str | None = None
    image_url: str | None = None
    pack_size_g: int | None = None
    subcategory: str = ""


@dataclass(frozen=True)
class Intent:
    name: IntentName
    query: str = ""
    quantity: int = 1
    product_id: str | None = None
    agent_plan: tuple[str, ...] = ()
    planned_action: dict[str, Any] | None = None
    requested_weight_g: int | None = None
    max_price_inr: int | None = None
    transcript_correction: str = ""


@dataclass(frozen=True)
class Quote:
    quote_id: str
    user_id: str
    product_id: str
    quantity: int
    unit_price_inr: int
    total_inr: int
    address: str
    payment_method: str
    status: str
    expires_at: str


@dataclass(frozen=True)
class Order:
    order_id: str
    user_id: str
    product_id: str
    quantity: int
    total_inr: int
    status: str
    delivery_status: str


@dataclass(frozen=True)
class Transcript:
    text: str
    language: Language
    confidence: float | None = None


def to_dict(value: Any) -> dict[str, Any]:
    """Convert supported dataclass domain values into JSON-ready dictionaries."""
    return asdict(value)
