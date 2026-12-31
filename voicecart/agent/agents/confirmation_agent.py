"""Only an explicit user response may commit a pending transaction."""

from voicecart.domain.messages import message
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext
from voicecart.services.intent_service import APPROVAL_TOOLS


class ConfirmationAgent(SpecialistAgent):
    name = "confirmation_agent"

    def run(self, context: AgentContext) -> str:
        pending = context.pending_action
        if not pending or pending.get("type") not in APPROVAL_TOOLS:
            return message(context.language, "no_pending_confirmation")

        decision = context.services.intents._confirmation(context.transcript)
        if not decision or decision != context.intent.name:
            return message(context.language, "confirm_clarify")
        # A repeated reply or a simultaneous change to the quote must not commit it twice.
        if not context.services.repository.consume_pending_action(
            context.conversation_id, context.user_id, pending
        ):
            return message(context.language, "pending_changed")

        services = context.services
        user_id, language = context.user_id, context.language
        conversation_id = context.conversation_id
        if context.intent.name == "cancel":
            if pending.get("type") == "purchase":
                services.commerce.release_quote(pending.get("quote_id", ""), user_id)
            return message(language, "cancelled")
        if context.intent.name != "confirm":
            return message(language, "confirm_clarify")
        if pending.get("type") == "purchase":
            order, error = services.commerce.confirm_quote(pending["quote_id"], user_id, services.payments)
            if not order:
                return message(language, "payment_error", reason=error)
            offered = services.repository.offer_pending_action(
                conversation_id, user_id, language,
                {"type": "feedback", "order_id": order["order_id"]},
            )
            receipt = message(language, "order", order_id=order["order_id"], status=order["delivery_status"])
            return receipt + "\n\n" + message(language, "feedback_prompt") if offered else receipt
        if pending.get("type") == "return":
            result = services.commerce.create_return(user_id, pending["order_id"])
            if not result:
                return message(language, "return_ineligible")
            return message(language, "return_created", return_id=result["return_id"])
        if pending.get("type") == "delete":
            order = services.repository.get_order(pending["order_id"], user_id)
            if not order or not services.repository.delete_demo_order_detail(user_id, order["order_id"]):
                return message(language, "order_not_found")
            return message(
                language, "order_deleted", order_id=order["order_id"],
                item=order.get("product_name") or order["product_id"],
                quantity=order["quantity"], total=order["total_inr"],
            )
        return message(language, "no_pending_confirmation")
