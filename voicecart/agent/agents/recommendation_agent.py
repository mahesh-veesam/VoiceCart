"""Read-only suggestions grounded in the catalog and the current shopper's history."""

from collections import Counter
from dataclasses import replace
import re

from voicecart.services.product_helpers import package_count_for_weight, product_line
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext, StepResult
from voicecart.domain.models import Product


_COPY = {
    "en": (
        "Here are my recommendations.",
        "These alternatives are available. Which would you like?",
        "I couldn't find an available match. Would you like to change the product or budget?",
    ),
    "te": (
        "నా సూచనలు ఇవి.",
        "ఈ ప్రత్యామ్నాయాలు అందుబాటులో ఉన్నాయి. మీకు ఏది కావాలి?",
        "సరిపోయే ఉత్పత్తి అందుబాటులో లేదు. ఉత్పత్తి లేదా బడ్జెట్ మార్చాలనుకుంటున్నారా?",
    ),
    "hi": (
        "मेरे सुझाव ये हैं।",
        "ये विकल्प उपलब्ध हैं। आप कौन सा चाहेंगे?",
        "कोई उपयुक्त उत्पाद उपलब्ध नहीं मिला। क्या आप उत्पाद या बजट बदलना चाहेंगे?",
    ),
}


def _dislikes(feedback: list[dict]) -> set[str]:
    """A low service rating alone says nothing about a particular product."""
    dislikes = set()
    for entry in feedback:
        if entry["rating"] > 2:
            continue
        comment = (entry["comment"] or "").casefold().strip(" .!?।")
        match = re.fullmatch(
            r"(?:avoid|i dislike|i don't like|i do not like|don't recommend) (?:the )?(.+)"
            r"|(?:मुझे )?(.+?) पसंद नहीं(?: है)?"
            r"|(?:నాకు )?(.+?) (?:నచ్చలేదు|వద్దు)",
            comment,
        )
        if match:
            dislikes.add(next(part for part in match.groups() if part))
    return dislikes


def _related(product: Product, anchor: Product) -> bool:
    """Require a shared product type, not just a broad aisle like Groceries."""
    if product.category != anchor.category or product.subcategory != anchor.subcategory:
        return False
    # Some subcategories include different items (for example Sugar & Salt).
    words = set(re.findall(r"[a-z]{3,}", product.name.casefold()))
    shared = words.intersection(re.findall(r"[a-z]{3,}", anchor.name.casefold()))
    return bool(shared - {"fresh", "classic", "premium", "pack", "with", "men", "women"})


def _type_matches(products: list[Product], query: str) -> list[Product]:
    """Allow a missing variety such as 'jasmine rice' to map to the Rice type."""
    phrase = " " + query.casefold()
    return [
        item for item in products
        if item.subcategory and phrase.endswith((
            " " + item.subcategory.casefold(), " " + item.subcategory.casefold().removesuffix("s"),
        ))
    ]


class RecommendationAgent(SpecialistAgent):
    name = "recommendation_agent"

    def execute(self, context: AgentContext) -> StepResult:
        reply, ids = self.recommend(context)
        return StepResult(reply, "ok" if ids else "no_match", ids)

    def run(self, context: AgentContext) -> str:
        return self.recommend(context)[0]

    def recommend(self, context: AgentContext) -> tuple[str, tuple[str, ...]]:
        """Return display text and catalog IDs so reflection never has to parse prose."""
        services = context.services
        repo = services.repository
        intent = context.intent
        action = context.planned_action or {}
        query = intent.query.strip() or action.get("query", "").strip()
        budget = intent.max_price_inr or action.get("max_price_inr")
        weight = intent.requested_weight_g or action.get("requested_weight_g")
        quantity = max(intent.quantity, action.get("quantity", 1))
        heading, alternatives, no_match = _COPY.get(context.language, _COPY["en"])
        explicit = intent.name == "recommend"
        if not explicit and not (query or intent.product_id):
            return no_match, ()

        catalog = {item.product_id: item for item in services.catalog.list_products()}
        if intent.product_id or query in catalog:
            anchor = catalog.get(intent.product_id or query)
            matches = [anchor] if anchor else []
        elif query:
            matches = services.catalog.search(query)
            # A search for "laptop" may also match a laptop bag or charger.
            if matches:
                matches = _type_matches(matches, query) or matches
            else:
                matches = _type_matches(list(catalog.values()), query)
                explicit = False
        else:
            matches = list(catalog.values())
        if context.candidate_ids:
            matches = [item for item in matches if item.product_id in context.candidate_ids]
        if not matches:
            return no_match, ()

        ordered = [
            catalog[str(order["product_id"])] for order in repo.list_orders(context.user_id)[:20]
            if order["status"] == "confirmed" and str(order["product_id"]) in catalog
        ]
        categories = Counter(item.category for item in ordered)
        types = Counter((item.category, item.subcategory) for item in ordered if item.subcategory)
        dislikes = _dislikes(repo.list_feedback(context.user_id))
        used = repo.inventory_in_use()

        def rank(item: Product) -> tuple:
            return (
                -types[item.category, item.subcategory], -categories[item.category],
                -(item.rating or 0), item.price_inr, item.product_id,
            )

        def select(candidates: list[Product]) -> list[tuple[Product, int]]:
            picks = []
            for item in sorted(candidates, key=rank):
                count = package_count_for_weight(item, weight, quantity)
                if not 1 <= count <= 20 or not item.stock or item.stock < count:
                    continue
                if budget is not None and count * item.price_inr > budget:
                    continue
                names = (item.name, item.name_hi, item.name_te)
                if any(f" {word} " in f" {name.casefold()} " for word in dislikes for name in names if name):
                    continue
                available = item.stock - used.get(item.product_id, 0)
                if available >= count:
                    picks.append((replace(item, stock=available), count))
                if len(picks) == 3:
                    break
            return picks

        picks = select(matches)
        if not picks and len(matches) == 1 and not context.candidate_ids:
            anchor = matches[0]
            picks = select([item for item in catalog.values() if item != anchor and _related(item, anchor)])
            explicit = False
        if not picks:
            return no_match, ()

        lines = [heading if explicit else alternatives]
        for index, (item, count) in enumerate(picks, 1):
            line = product_line(item, context.language)
            if count > 1:
                line += f" · × {count} = ₹{count * item.price_inr:,.2f}"
            lines.append(f"{index}. {line}")
        return "\n".join(lines), tuple(item.product_id for item, _ in picks)
