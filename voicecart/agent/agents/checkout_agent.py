"""Prepare a quote only for a verified selection or an explicit reorder."""

from dataclasses import replace

from voicecart.domain.messages import message
from voicecart.services.product_helpers import package_count_for_weight, product_name
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext, StepResult
from voicecart.services.commerce_service import InsufficientStockError


class CheckoutAgent(SpecialistAgent):
    name = "checkout_agent"

    def run(self, context: AgentContext) -> str:
        return self.execute(context).reply

    def execute(self, context: AgentContext) -> StepResult:
        services, intent, language = context.services, context.intent, context.language
        action = context.planned_action or {}
        if intent.name != "purchase" or action.get("tool_name") == "clarify":
            return StepResult(message(language, "which_product"), "needs_input")

        if action.get("tool_name") == "reorder_last_order":
            orders = services.repository.list_orders(context.user_id)
            previous = next((order for order in orders if order["status"] == "confirmed"), None)
            if not previous:
                return StepResult(message(language, "no_order"), "needs_input")
            product_id, quantity = previous["product_id"], int(previous["quantity"])
        elif context.selection and context.candidate_ids == (context.selection.product_id,):
            product_id, quantity = context.selection.product_id, context.selection.packs
        else:
            return StepResult(message(language, "which_product"), "needs_input")

        product = services.catalog.get(product_id)
        request = replace(intent, product_id=product_id, quantity=quantity)
        if not product:
            return StepResult(message(language, "no_match"), "no_match", request=request)
        quantity = package_count_for_weight(product, intent.requested_weight_g, quantity)
        if context.selection and (
            quantity != context.selection.packs or product.pack_size_g != context.selection.pack_size_g
            or product.price_inr * quantity != context.selection.total_inr
        ):
            return StepResult(message(language, "product_changed"), "needs_input")
        if quantity < 1 or quantity > 20:
            return StepResult(message(language, "quantity"), "needs_input")
        if intent.max_price_inr is not None and product.price_inr * quantity > intent.max_price_inr:
            reply = message(language, "over_budget", max_price=intent.max_price_inr)
            return StepResult(reply, "over_budget", request=request)

        preferences = services.repository.get_preferences(context.user_id)
        if not preferences["address"].strip():
            return StepResult(message(language, "address"), "needs_input")
        try:
            quote = services.commerce.create_quote(
                context.user_id, product.product_id, quantity,
                preferences["address"], preferences["payment_method"],
            )
        except InsufficientStockError:
            return StepResult(message(language, "stock"), "out_of_stock", request=request)

        try:
            if intent.max_price_inr is not None and quote["total_inr"] > intent.max_price_inr:
                services.commerce.release_quote(quote["quote_id"], context.user_id)
                reply = message(language, "over_budget", max_price=intent.max_price_inr)
                return StepResult(reply, "over_budget", request=request)
            if quote["total_inr"] != product.price_inr * quantity or quote["product_name"] != product.name:
                services.commerce.release_quote(quote["quote_id"], context.user_id)
                return StepResult(message(language, "product_changed"), "needs_input")
            reply = message(
                language, "quote", item=product_name(product, language),
                quantity=quote["quantity"], total=quote["total_inr"],
                address=quote["address"], payment=quote["payment_method"],
            )
            offered = services.repository.offer_pending_action(
                context.conversation_id, context.user_id, language,
                {"type": "purchase", "quote_id": quote["quote_id"]},
            )
            if not offered:
                services.commerce.release_quote(quote["quote_id"], context.user_id)
                return StepResult(message(language, "pending_changed"), "needs_input")
        except Exception:
            services.commerce.release_quote(quote["quote_id"], context.user_id)
            raise
        return StepResult(reply, "awaiting_confirmation", (product_id,))
