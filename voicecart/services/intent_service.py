"""LLM supervisor for English, Telugu, and Hindi request understanding and planning."""

import re
import unicodedata

from voicecart.domain.models import Intent
from voicecart.prompts.supervisor import local_supervisor_prompt, supervisor_prompt
from voicecart.schemas.intent import IntentSchema
from voicecart.services.llm_service import AgentLLMService


APPROVAL_TOOLS = {
    "purchase": "confirm_purchase",
    "return": "confirm_return",
    "delete": "confirm_delete",
}
_WEIGHT = re.compile(
    r"(?<!\w)(\d+(?:\.\d+)?)\s*(kilograms?|kilos?|kgs?|grams?|g|కిలోలు|కిలో|కేజీలు|కేజీ|గ్రాములు|किलोग्राम|किलो|ग्राम)(?![A-Za-z])"
)
_BUDGET = re.compile(
    r"(?:\b(?:under|below|less than|up to|within|maximum|max)\s*(?:₹|rs\.?|inr)?\s*"
    r"(?P<before>\d[\d,]*(?:\.\d+)?)\s*(?:rupees|inr|रुपये|రూపాయలు)?"
    r"|(?:₹\s*)?(?P<after>\d[\d,]*(?:\.\d+)?)\s*(?:रुपये|रुपए|రూపాయల|రూపాయలు)?\s*"
    r"(?:तक|से कम|లోపు|కంటే తక్కువ))",
    re.IGNORECASE,
)


def _words(text: str) -> str:
    """Preserve Indic vowel signs, viramas and other marks when removing punctuation."""
    return " ".join("".join(
        char if unicodedata.category(char)[0] in {"L", "M", "N"} else " "
        for char in unicodedata.normalize("NFC", text.casefold())
    ).split())


class IntentService:
    def __init__(self, llms: AgentLLMService):
        self.llms = llms

    def extract(
        self,
        text: str,
        pending_action: dict | None = None,
        model_choice: str = "auto",
        history: list[dict] | None = None,
    ) -> Intent:
        pending_type = (pending_action or {}).get("type")
        decision = self._confirmation(text)
        if pending_type == "selection":
            selected = self.selection(text, pending_action)
            if selected:
                return selected
        if pending_type in APPROVAL_TOOLS and decision:
            tool = APPROVAL_TOOLS[pending_type] if decision == "confirm" else "cancel_action"
            return Intent(
                decision, agent_plan=("confirmation_agent",), planned_action={"tool_name": tool}
            )
        if decision and not pending_type:
            return Intent(
                "clarify", agent_plan=("clarification_agent",),
                planned_action={"tool_name": "clarify", "reason": "no_pending_confirmation"},
            )

        recommendation = self.direct_recommendation(text)
        if recommendation:
            return recommendation

        task_state = f"Pending action: {pending_type or 'none'}."
        prior_turns = "\n".join(
            f"{message['role']}: {message['content']}" for message in (history or [])[-10:]
        )
        prompt = supervisor_prompt(text, task_state, prior_turns)

        if self._asks_to_order_another_unspecified_product(text):
            return Intent(
                "purchase",
                agent_plan=("checkout_agent",),
                planned_action={
                    "tool_name": "clarify",
                    "reason": "Which product would you like to order?",
                },
            )

        # Keep local CPU inference inside the context window even after a long product list.
        local_prompt = local_supervisor_prompt(text, pending_type, prior_turns)
        parsed = self.llms.invoke_structured(prompt, IntentSchema, model_choice, local_prompt=local_prompt)
        normalized_request = _words(text)
        comparison_terms = (
            "compare", "comparison", "contrast", "difference between",
            "పోల్చు", "పోలిక", "తేడా", "तुलना", "अंतर", "मुकाबला",
        )
        if parsed.intent == "compare" and not any(
            term in normalized_request for term in comparison_terms
        ):
            # A single-product browse request must not be turned into an LLM-made
            # comparison just because the planner selected the wrong tool.
            query = parsed.query.strip()
            return Intent(
                "search",
                query=query,
                quantity=parsed.quantity,
                agent_plan=("catalog_agent",),
                planned_action={
                    "tool_name": "search_products",
                    "query": query,
                    "max_price_inr": parsed.max_price_inr,
                },
                requested_weight_g=parsed.requested_weight_g,
                max_price_inr=parsed.max_price_inr,
                transcript_correction=parsed.transcript_correction.strip(),
            )
        if self._asks_for_delivery_details(text) and (
            parsed.intent != "track" or parsed.first_action.tool_name != "lookup_order"
        ):
            order_id_match = re.search(r"\bVC-[A-Z0-9]+\b", text, re.IGNORECASE)
            order_id = order_id_match.group(0).upper() if order_id_match else parsed.first_action.order_id
            return Intent(
                "track",
                query=parsed.query.strip(),
                agent_plan=("order_tracking_agent",),
                planned_action={"tool_name": "lookup_order", "order_id": order_id},
            )
        if (
            self._asks_to_reorder_last_order(text)
            and (
                parsed.intent != "purchase"
                or parsed.first_action.tool_name != "reorder_last_order"
            )
        ):
            # Keep common paraphrases reliable if the supervisor LLM classifies
            # one as a generic search or a new order. The specialist still creates
            # a fresh quote and the user must confirm it before checkout.
            return Intent(
                "purchase",
                agent_plan=("checkout_agent",),
                planned_action={"tool_name": "reorder_last_order"},
            )
        if (
            parsed.intent in {"confirm", "cancel"}
            or "confirmation_agent" in parsed.agent_plan
            or (pending_type in APPROVAL_TOOLS and parsed.intent == "clarify")
        ):
            return Intent(
                "clarify",
                agent_plan=("clarification_agent",),
                planned_action={"tool_name": "clarify"},
            )
        requested_weight_g = parsed.requested_weight_g
        if parsed.intent != "compare" and parsed.quantity == 1:
            requested_weight_g = requested_weight_g or self._requested_weight_grams(text)
        max_price_inr = parsed.max_price_inr or self._max_price_inr(text)

        plan = tuple(parsed.agent_plan)
        planned_action = parsed.first_action.model_dump()
        if parsed.intent == "search" and planned_action.get("tool_name") == "compare_products":
            planned_action = {
                "tool_name": "search_products",
                "query": parsed.query.strip(),
                "max_price_inr": max_price_inr,
            }
        return Intent(
            parsed.intent,
            parsed.query.strip(),
            parsed.quantity,
            agent_plan=plan,
            planned_action=planned_action,
            requested_weight_g=requested_weight_g,
            max_price_inr=max_price_inr,
            transcript_correction=parsed.transcript_correction.strip(),
        )

    @staticmethod
    def selection(text: str, pending: dict) -> Intent | None:
        """Resolve a short follow-up against the saved display order, without a model guess."""
        decision = IntentService._confirmation(text)
        if decision:
            reason = "cancelled" if decision == "cancel" else "which_product"
            return Intent(
                "clarify", agent_plan=("clarification_agent",),
                planned_action={"tool_name": "clarify", "reason": reason},
            )
        phrase = _words(text)
        match = re.fullmatch(
            r"(?:(order|buy) )?(?:the |option )?(\d+|first|second|third|fourth|fifth|sixth"
            r"|पहला|दूसरा|तीसरा|चौथा|पाँचवाँ|छठा|మొదటిది|రెండోది|మూడోది|నాలుగోది|ఐదోది|ఆరోది)"
            r"(?: one| product| option| वाला)?(?: (ऑर्डर करो|ఆర్డర్ చేయండి))?",
            phrase,
        )
        if not match:
            return None
        token = match[2]
        ordinals = (
            ("first", "पहला", "మొదటిది"), ("second", "दूसरा", "రెండోది"),
            ("third", "तीसरा", "మూడోది"), ("fourth", "चौथा", "నాలుగోది"),
            ("fifth", "पाँचवाँ", "ఐదోది"), ("sixth", "छठा", "ఆరోది"),
        )
        number = int(token) if token.isdecimal() else next(
            i for i, labels in enumerate(ordinals, 1) if token in labels
        )
        ids = pending["product_ids"]
        if not 1 <= number <= len(ids):
            return Intent(
                "clarify", agent_plan=("clarification_agent",),
                planned_action={"tool_name": "clarify", "reason": "which_product"},
            )
        purchase = pending["purchase"] or match[1] or match[3]
        product_id = ids[number - 1]
        return Intent(
            "purchase" if purchase else "search", product_id=product_id, query=product_id,
            agent_plan=("catalog_agent", "checkout_agent") if purchase else ("catalog_agent",),
            planned_action={"tool_name": "search_products", "query": product_id},
            quantity=pending["quantity"], requested_weight_g=pending.get("requested_weight_g"),
            max_price_inr=pending.get("max_price_inr"),
        )

    @staticmethod
    def direct_recommendation(text: str) -> Intent | None:
        """Route simple suggestion requests locally. Leave complex, multi-step plans to the supervisor."""
        phrase = " ".join(text.casefold().split()).strip(".!?,।॥ ")
        if re.search(r"\b(?:and|then|buy|order|compare|return|delete)\b|और|మరియు", phrase):
            return None
        match = re.fullmatch(
            r"(?:(?:can|could|would) you )?(?:please )?(?:recommend|suggest|recommendations|suggestions)"
            r"(?: me)?(?: for me)?(?: (.*))?"
            r"|(?:मुझे |मेरे लिए )?(.*?)\s*(?:सुझाओ|सुझाएँ|सुझाएं|सुझाइए|की सिफारिश करें)"
            r"|(?:నాకు )?(.*?)\s*(?:సూచించండి|సూచించు|సిఫార్సు చేయండి|సిఫార్సు చేయి)",
            phrase,
        )
        if not match:
            return None
        query = next((part for part in match.groups() if part), "")
        budget = IntentService._max_price_inr(query)
        weight = IntentService._requested_weight_grams(query)
        query = _WEIGHT.sub(" ", IntentService.without_budget(query))
        count = re.search(r"(\d+)\s*(?:packs?|packets?|bags?|पैकेट|ప్యాకెట్లు)(?: of)?(?=\s|$)", query)
        quantity = int(count[1]) if count else 1
        if count:
            query = query[:count.start()] + " " + query[count.end():]
        if not 1 <= quantity <= 20 or (weight is not None and not 1 <= weight <= 200_000):
            return None
        query = re.sub(
            r"\b(?:some|a|an|the|best|good|something|items?|products?|for me|please|personalized)\b",
            " ", query,
        )
        query = " ".join(word for word in query.split() if word not in {
            "for", "me",
            "कोई", "अच्छा", "अच्छे", "उत्पाद", "सामान", "कुछ", "మంచి", "ఉత్పత్తులు", "ఏదైనా",
        })
        return Intent(
            "recommend", query=query, quantity=quantity,
            requested_weight_g=weight, max_price_inr=budget,
            agent_plan=("recommendation_agent",),
            planned_action={
                "tool_name": "recommend_products", "query": query, "quantity": quantity,
                "max_price_inr": budget, "requested_weight_g": weight,
            },
        )

    @staticmethod
    def _asks_to_order_another_unspecified_product(text: str) -> bool:
        normalized = _words(text)
        asks_to_order = any(term in normalized for term in (
            "order", "buy", "purchase", "ఆర్డర్", "కొనాలి", "కొనుగోలు", "ऑर्डर", "खरीदना", "मँगाना",
        ))
        references_unspecified_product = any(term in normalized for term in (
            "another product", "another item", "different product", "different item",
            "మరో ఉత్పత్తి", "వేరే ఉత్పత్తి", "మరో వస్తువు",
            "एक और उत्पाद", "दूसरा उत्पाद", "दूसरी चीज़", "अलग उत्पाद",
        ))
        return asks_to_order and references_unspecified_product

    @staticmethod
    def _asks_to_reorder_last_order(text: str) -> bool:
        """Recognize clear, product-unspecified paraphrases for repeating an order."""
        normalized = _words(text)
        phrases = (
            "order again", "buy again", "purchase again",
            "reorder my last order", "reorder the last order",
            "reorder my previous order", "reorder the previous order",
            "repeat my last order", "repeat the last order", "repeat my previous order",
            "repeat the previous order", "repeat my last purchase", "repeat the last purchase",
            "place the same order", "same order as last time", "same order as before",
            "my previous purchase again", "my last purchase again", "order the same as last time",
            "మళ్లీ ఆర్డర్", "మళ్ళీ ఆర్డర్", "మళ్లీ కొనాలి", "మళ్ళీ కొనాలి",
            "फिर से ऑर्डर", "दोबारा ऑर्डर", "पिछला ऑर्डर फिर से", "पिछली खरीद दोबारा",
        )
        standalone_reorder = normalized in {
            "reorder", "please reorder", "i want to reorder", "i would like to reorder",
            "can you reorder", "could you reorder", "re order", "please re order",
        }
        return standalone_reorder or any(phrase in normalized for phrase in phrases)

    @staticmethod
    def _asks_for_delivery_details(text: str) -> bool:
        normalized = _words(text)
        phrases = (
            "delivery details", "details of the delivery", "delivery date",
            "expected delivery", "delivery status", "when will my order arrive",
            "when will the order arrive", "when is my order coming",
            "డెలివరీ వివరాలు", "డెలివరీ తేదీ", "డెలివరీ ఎప్పుడు",
            "डिलीवरी की जानकारी", "डिलीवरी की तारीख", "ऑर्डर कब आएगा", "ऑर्डर कब पहुंचेगा",
        )
        return any(phrase in normalized for phrase in phrases)

    @staticmethod
    def _requested_weight_grams(text: str) -> int | None:
        """Recover an explicitly spoken metric weight if the model omitted the unit field."""
        match = _WEIGHT.search(text.casefold())
        if not match:
            return None
        amount = float(match.group(1))
        unit = match.group(2)
        return round(amount * (1000 if unit.startswith(("k", "కి", "కే", "किलो")) else 1))

    @staticmethod
    def without_budget(query: str) -> str:
        return " ".join(_BUDGET.sub(" ", query).split())

    @staticmethod
    def _max_price_inr(text: str) -> int | None:
        """Recover a spoken numeric budget if the supervisor omitted the field."""
        budget = _BUDGET.search(text.casefold())
        if not budget:
            return None
        try:
            amount = int(float((budget["before"] or budget["after"]).replace(",", "")))
        except (ValueError, OverflowError):
            return None
        return amount if amount > 0 else None

    @staticmethod
    def order_id(text: str) -> str:
        match = re.search(r"\bVC-[A-Z0-9]+\b", text, re.IGNORECASE)
        return match.group().upper() if match else ""

    @staticmethod
    def _confirmation(text: str) -> str | None:
        # Only a complete, explicit answer counts. In particular "जी नहीं" is a refusal
        # and "yes but change the address" is a separate request, never an approval.
        normalized = " ".join(text.casefold().split()).strip(".!,।॥ ").replace(", ", " ")
        yes = {
            "yes", "yeah", "yep", "confirm", "confirmed", "yes please", "please confirm",
            "yes confirm", "yes i confirm", "i confirm", "అవును", "అవునండి", "ఖరారు చేయండి",
            "हाँ", "हां", "जी हाँ", "जी हां", "हाँ जी", "हां जी", "पुष्टि करें",
        }
        no = {
            "no", "nope", "cancel", "no thanks", "no cancel", "please cancel", "cancel it",
            "వద్దు", "కాదు", "లేదు", "రద్దు", "రద్దు చేయండి", "చేయకండి",
            "नहीं", "ना", "जी नहीं", "जी ना", "रद्द", "रद्द करें", "रद्द करो", "मत करें",
        }
        if normalized in yes:
            return "confirm"
        if normalized in no:
            return "cancel"
        return None
