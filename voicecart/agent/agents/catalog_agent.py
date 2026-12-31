"""Catalog search produces verified product IDs for reflection and checkout."""

from dataclasses import replace
import re

from voicecart.domain.messages import message
from voicecart.services.product_helpers import clean_budget_query, package_count_for_weight, product_line, product_name, products_for
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext, Selection, StepResult


class CatalogAgent(SpecialistAgent):
    name = "catalog_agent"

    def run(self, context: AgentContext) -> str:
        return self.execute(context).reply

    def execute(self, context: AgentContext) -> StepResult:
        services, intent, language = context.services, context.intent, context.language
        action = self.choose_tool(context, {
            "search_products": "Search the catalog using a product name, category or ID.",
            "compare_products": "Compare multiple catalog products.",
            "clarify": "Ask for missing product details.",
        })
        if action.tool_name == "clarify":
            return StepResult(action.reason or message(language, "clarify"), "needs_input")

        query = intent.product_id or intent.query.strip() or action.query.strip()
        budget = intent.max_price_inr or action.max_price_inr
        if budget is not None and not intent.product_id:
            query = clean_budget_query(query)
        buying = intent.name == "purchase"
        comparing = intent.name == "compare" or action.tool_name == "compare_products"
        if buying and not query:
            return StepResult(message(language, "which_product"), "needs_input")

        if intent.product_id:
            selected = services.catalog.get(intent.product_id)
            products = [selected] if selected else []
        elif comparing:
            products = self._comparison(services, query)
        else:
            products = products_for(services.catalog, query)
        request = replace(intent, query=query, max_price_inr=budget)
        if len(products) == 1:
            request = replace(request, product_id=products[0].product_id)
        if intent.requested_weight_g:
            products = [
                p for p in products
                if 1 <= package_count_for_weight(p, intent.requested_weight_g, intent.quantity) <= 20
            ]
        if not products:
            return StepResult(message(language, "no_match"), "no_match", request=request)

        def count(product):
            return package_count_for_weight(product, intent.requested_weight_g, intent.quantity)

        if budget is not None:
            products = [p for p in products if count(p) * p.price_inr <= budget]
            if not products:
                reply = message(language, "over_budget", max_price=budget)
                return StepResult(reply, "over_budget", request=request)
            products.sort(key=lambda p: (count(p) * p.price_inr, -float(p.rating or 0)))
        if comparing and len(products) < 2:
            return StepResult(message(language, "compare_more"), "needs_input")

        used = services.repository.inventory_in_use()
        products = [
            replace(p, stock=max(0, p.stock - used.get(p.product_id, 0))) if p.stock is not None else p
            for p in products
        ]
        if buying or all(p.stock is not None for p in products):
            available = [p for p in products if (p.stock or 0) >= count(p)]
            if not available:
                return StepResult(message(language, "stock"), "out_of_stock", request=request)
            if buying:
                products = available

        # A unique checkout candidate will be presented in the actual quote.
        if buying and len(products) == 1:
            item = products[0]
            packs = count(item)
            return StepResult(
                "", product_ids=(item.product_id,), request=replace(request, product_id=item.product_id),
                selection=Selection(
                    item.product_id, packs, item.price_inr * packs, item.stock or 0, item.pack_size_g,
                ),
            )
        if budget is None or buying:
            products = products[:6]
        cards = []
        for product in products:
            card = product_line(product, language)
            packs = count(product)
            if packs > 1:
                card += f" · × {packs} = ₹{packs * product.price_inr:,.2f}"
            cards.append(f"{len(cards) + 1}. {card}" if buying else card)
        if budget is not None and not buying:
            reply = message(
                language, "budget_products", count=len(products), max_price=budget, items="\n".join(cards),
            )
        else:
            reply = message(language, "compare" if comparing else "products", items="\n".join(cards))
        images = [
            f"![{product_name(product, language)}]({product.image_url})"
            for product in products if product.image_url
        ]
        if images:
            reply += "\n\n" + "\n".join(images)
        return StepResult(reply, product_ids=tuple(product.product_id for product in products))

    @staticmethod
    def _comparison(services, query):
        parts = [part.strip() for part in re.split(
            r"\s+(?:and|versus|vs\.?|और|మరియు)\s+|,", query, flags=re.IGNORECASE,
        ) if part.strip()]
        if len(parts) < 2:
            return products_for(services.catalog, query) if query else []
        groups = [products_for(services.catalog, part) for part in parts]
        if not all(groups):
            return []
        # Show at least one match from each side before other matches for the same term.
        ordered = [group[0] for group in groups] + [p for group in groups for p in group[1:]]
        return list({p.product_id: p for p in ordered}.values())
