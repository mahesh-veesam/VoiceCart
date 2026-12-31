"""Input shared with one specialist agent for a graph turn."""

from dataclasses import dataclass
from typing import Any, Literal

from voicecart.domain.models import Intent
from voicecart.integrations.ports import CatalogPort, PaymentProviderPort
from voicecart.repositories.ports import ShopperRepository
from voicecart.services.commerce_service import CommerceService
from voicecart.services.intent_service import IntentService
from voicecart.services.llm_service import AgentLLMService


@dataclass(frozen=True)
class AgentServices:
    """Shared capabilities. No graph, transcript or account state is stored here."""

    repository: ShopperRepository
    catalog: CatalogPort
    commerce: CommerceService
    payments: PaymentProviderPort
    llms: AgentLLMService
    intents: IntentService


@dataclass(frozen=True)
class AgentContext:
    services: AgentServices
    intent: Intent
    conversation_id: str
    user_id: str
    language: str
    model_choice: str = "auto"
    pending_action: dict[str, Any] | None = None
    planned_action: dict[str, Any] | None = None
    prior_agent_results: tuple[str, ...] = ()
    transcript: str = ""
    candidate_ids: tuple[str, ...] = ()
    selection: "Selection | None" = None


@dataclass(frozen=True)
class Selection:
    """The catalog facts used to authorize a quote, valid only within this turn."""

    product_id: str
    packs: int
    total_inr: float
    available: int
    pack_size_g: int | None


@dataclass(frozen=True)
class StepResult:
    """Facts for the next decision, independent of the displayed language."""

    reply: str
    status: Literal[
        "ok", "no_match", "out_of_stock", "over_budget", "needs_input", "awaiting_confirmation"
    ] = "ok"
    product_ids: tuple[str, ...] = ()
    request: Intent | None = None
    selection: Selection | None = None
