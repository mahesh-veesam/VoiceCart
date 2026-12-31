"""Returns specialist for policy checks and confirmation-gated requests."""

from voicecart.domain.messages import message
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext
from voicecart.services.intent_service import IntentService


class ReturnsAgent(SpecialistAgent):
    name = "returns_agent"

    def run(self, context: AgentContext) -> str:
        services = context.services
        action = self.choose_tool(context, {
            "check_return_eligibility": "Look up the user's order and apply the return policy; prepare a request only after explicit confirmation.",
            "clarify": "Ask for the order ID if no saved order can be identified.",
        })
        if action.tool_name == "clarify":
            return self.respond(context, message(context.language, "no_order"))
        order_id = (
            IntentService.order_id(context.transcript) or action.order_id.strip().upper()
            or IntentService.order_id(action.query) or None
        )
        check = services.commerce.check_return(context.user_id, order_id)
        order = check.order
        if not order:
            return message(context.language, "order_not_found" if order_id else "no_order")
        if check.existing_return_id:
            return message(context.language, "return_exists", return_id=check.existing_return_id)
        if not check.eligible:
            return message(context.language, "return_wait", status=order["delivery_status"])
        if not services.repository.offer_pending_action(
            context.conversation_id,
            context.user_id,
            context.language,
            {"type": "return", "order_id": order["order_id"]},
        ):
            return message(context.language, "pending_changed")
        facts = message(
            context.language,
            "return_summary",
            order_id=order["order_id"],
            total=order["total_inr"],
        )
        return facts
