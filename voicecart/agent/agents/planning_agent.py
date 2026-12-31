"""Turn the supervisor's proposal into a bounded, permission-checked plan."""

from dataclasses import replace

from voicecart.domain.models import Intent
from voicecart.services.intent_service import APPROVAL_TOOLS, IntentService


class PlanningAgent:
    name = "planning_agent"

    # The goal sets the maximum authority for this turn. Only product discovery
    # may precede a quote. No proposal can schedule approval after another step.
    _specialists = {
        "search": "catalog_agent",
        "compare": "catalog_agent",
        "recommend": "recommendation_agent",
        "purchase": "checkout_agent",
        "track": "order_tracking_agent",
        "delete_order": "order_tracking_agent",
        "return": "returns_agent",
        "feedback": "feedback_agent",
        "clarify": "clarification_agent",
    }

    def run(self, intent: Intent, pending: dict | None, transcript: str) -> Intent:
        proposal = intent.agent_plan
        action = intent.planned_action or {}
        if intent.name in {"confirm", "cancel"}:
            if (
                (pending or {}).get("type") in APPROVAL_TOOLS
                and IntentService._confirmation(transcript) == intent.name
            ):
                return replace(intent, agent_plan=("confirmation_agent",))
            return self.clarify()
        if (
            intent.name not in self._specialists
            or "confirmation_agent" in proposal
            or action.get("tool_name") in {*APPROVAL_TOOLS.values(), "cancel_action"}
        ):
            return self.clarify()

        goal = self._specialists[intent.name]
        plan = (goal,)
        if intent.name == "purchase" and proposal[:1] == ("recommendation_agent",):
            # A recommendation always requires the shopper to choose an item.
            plan = ("recommendation_agent",)
        elif intent.name == "purchase" and proposal[:1] == ("catalog_agent",) and goal in proposal:
            if action.get("tool_name") not in {"search_products", "compare_products", "clarify"}:
                return self.clarify()
            plan = ("catalog_agent", goal)
        elif (
            intent.name == "purchase" and action.get("tool_name") == "prepare_order_quote"
            and (intent.query.strip() or action.get("query", "").strip() or intent.product_id)
        ):
            # Resolve an item to actual catalog IDs before reserving stock.
            plan = ("catalog_agent", goal)
            action = {**action, "tool_name": "search_products"}
        elif intent.name == "recommend" and proposal[:1] == ("catalog_agent",):
            plan = ("catalog_agent", goal)
        elif proposal and proposal[0] != goal:
            return self.clarify()

        tool = action.get("tool_name")
        if tool == "delete_order_detail" and intent.name != "delete_order":
            return self.clarify()
        if intent.name == "delete_order" and tool != "delete_order_detail":
            return self.clarify()

        budgets = [
            v for v in (intent.max_price_inr, action.get("max_price_inr"), IntentService._max_price_inr(transcript))
            if v is not None
        ]
        quantity = intent.quantity if intent.quantity != 1 else action.get("quantity", 1)
        weight = intent.requested_weight_g or action.get("requested_weight_g")
        if intent.name != "compare" and quantity == 1:
            weight = IntentService._requested_weight_grams(transcript) or weight
        if weight is not None and not 1 <= weight <= 200_000:
            return self.clarify()
        return replace(
            intent, agent_plan=plan, planned_action=action or None,
            query=intent.query.strip() or action.get("query", "").strip(),
            max_price_inr=min(budgets) if budgets else None,
            requested_weight_g=weight, quantity=quantity,
        )

    @staticmethod
    def clarify() -> Intent:
        return Intent("clarify", agent_plan=("clarification_agent",), planned_action={"tool_name": "clarify"})
