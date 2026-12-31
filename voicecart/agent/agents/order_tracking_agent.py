"""Order specialist for retrieving the current demo user's order status."""

from datetime import date

from voicecart.domain.messages import message
from voicecart.services.product_helpers import product_name
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext
from voicecart.services.intent_service import IntentService


class OrderTrackingAgent(SpecialistAgent):
    name = "order_tracking_agent"

    def run(self, context: AgentContext) -> str:
        services = context.services
        action = self.choose_tool(context, {
            "lookup_order": "Find an order using a supplied order ID, conversation context, or the latest saved order. Return product, quantity, total price, delivery status, and expected delivery date.",
            "list_recent_orders": "List the user's five most recent saved orders with product, quantity, total, status, and expected delivery date.",
            "delete_order_detail": "Preview the requested order for deletion. Ask for confirmation before any change.",
            "clarify": "Ask the user for an order ID when no saved order can be identified.",
        })
        if action.tool_name == "clarify":
            return message(context.language, "no_order")
        explicit_id = IntentService.order_id(context.transcript)
        if action.tool_name == "list_recent_orders" and not explicit_id:
            orders = services.repository.list_orders(context.user_id)[:5]
            if not orders:
                return message(context.language, "no_order")
            lines = [self._order_line(context, order) for order in orders]
            return message(context.language, "recent_orders", items="\n".join(lines))

        if action.tool_name == "delete_order_detail":
            if context.intent.name != "delete_order":
                return message(context.language, "clarify")
            orders = services.repository.list_orders(context.user_id)
            if not orders:
                return message(context.language, "no_order")

            order_id = explicit_id or action.order_id.strip().upper() or IntentService.order_id(action.query)

            if order_id:
                order = services.repository.get_order(order_id, context.user_id)
                if not order:
                    return message(context.language, "order_not_found")
            elif action.order_selector == "latest" or len(orders) == 1:
                order = orders[0]
            else:
                choices = [self._order_line(context, candidate) for candidate in orders[:5]]
                return message(
                    context.language, "choose_order_to_delete", items="\n".join(choices)
                )

            product_name = self._product_name(services, context, order)
            if not services.repository.offer_pending_action(
                context.conversation_id, context.user_id, context.language,
                {"type": "delete", "order_id": order["order_id"]},
            ):
                return message(context.language, "pending_changed")
            return message(
                context.language,
                "delete_summary",
                order_id=order["order_id"],
                item=product_name,
                quantity=order["quantity"],
                total=order["total_inr"],
            )
        order_id = explicit_id or action.order_id.strip().upper() or IntentService.order_id(action.query)
        order = services.repository.get_order(order_id, context.user_id) if order_id else None
        if order_id and not order:
            return message(context.language, "order_not_found")
        if not order:
            orders = services.repository.list_orders(context.user_id)
            order = orders[0] if orders else None
        if not order:
            return message(context.language, "no_order")
        return self._order_line(context, order)

    def _order_line(self, context: AgentContext, order: dict) -> str:
        services = context.services
        product_name = self._product_name(services, context, order)
        total = float(order["total_inr"])
        formatted_total = f"{total:,.2f}".rstrip("0").rstrip(".")
        return message(
            context.language,
            "tracking",
            order_id=order["order_id"],
            item=product_name,
            quantity=order["quantity"],
            status=order["delivery_status"],
            total=formatted_total,
            expected_date=self._expected_date(order),
        )

    @staticmethod
    def _product_name(services, context: AgentContext, order: dict) -> str:
        product = services.catalog.get(order["product_id"])
        if product:
            return product_name(product, context.language)
        return order.get("product_name") or order.get("product_id", "Product")

    @staticmethod
    def _expected_date(order: dict) -> str:
        value = order.get("expected_delivery_at")
        if not value:
            return "unavailable"
        try:
            return date.fromisoformat(str(value)[:10]).strftime("%d %B %Y")
        except ValueError:
            return "unavailable"
