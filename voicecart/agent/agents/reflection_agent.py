"""Evaluate structured tool observations against the current shopping goal."""

from dataclasses import dataclass
from typing import Literal

from voicecart.agent.agents.context import StepResult
from voicecart.domain.models import Intent


@dataclass(frozen=True)
class Evaluation:
    decision: Literal["finish", "continue", "alternatives", "select_product"]
    reason: str


class ReflectionAgent:
    name = "reflection_agent"

    def run(self, intent: Intent, index: int, result: StepResult) -> Evaluation:
        current = intent.agent_plan[index]
        remaining = intent.agent_plan[index + 1:]
        if result.status in {"no_match", "out_of_stock", "over_budget"}:
            if current in {"catalog_agent", "checkout_agent"}:
                return Evaluation("alternatives", result.status)
            return Evaluation("finish", "no_alternatives")
        if result.status != "ok":
            return Evaluation("finish", result.status)
        if current == "recommendation_agent":
            return Evaluation("finish", "suggestions_require_selection")
        if not remaining:
            return Evaluation("finish", "complete")

        # Never allow a follow-up tool to reinterpret a failed/ambiguous lookup.
        if current != "catalog_agent" or not result.product_ids:
            return Evaluation("finish", "missing_evidence")
        if remaining[0] == "checkout_agent":
            if intent.name != "purchase" or len(result.product_ids) != 1:
                return Evaluation("select_product", "ambiguous_product")
            item = result.selection
            if (
                not item or item.product_id != result.product_ids[0]
                or (intent.product_id and item.product_id != intent.product_id)
                or not 1 <= item.packs <= 20
            ):
                return Evaluation("select_product", "unverified_selection")
            if intent.requested_weight_g:
                if not item.pack_size_g or item.pack_size_g * item.packs != intent.requested_weight_g:
                    return Evaluation("alternatives", "weight_mismatch")
            elif intent.quantity != item.packs:
                return Evaluation("select_product", "quantity_mismatch")
            if item.available < item.packs:
                return Evaluation("alternatives", "insufficient_stock")
            if intent.max_price_inr is not None and item.total_inr > intent.max_price_inr:
                return Evaluation("alternatives", "over_budget")
        elif remaining[0] != "recommendation_agent":
            return Evaluation("finish", "invalid_transition")
        return Evaluation("continue", "verified_candidates")
