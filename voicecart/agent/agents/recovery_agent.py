"""Decide how to recover without replaying an operation that may have written data."""

from dataclasses import dataclass
import re
from typing import Literal

from voicecart.domain.models import Intent
from voicecart.repositories.ports import RepositoryBusy, RepositoryError
from voicecart.schemas.intent import AgentActionSchema
from voicecart.services.intent_service import APPROVAL_TOOLS, IntentService
from voicecart.services.llm_service import LLMUnavailableError


@dataclass(frozen=True)
class RecoveryDecision:
    action: Literal["retry", "fallback", "stop"]
    message: str = ""
    intent: Intent | None = None


_MESSAGES = {
    "pending": {
        "en": "I couldn't understand the new request. Your previous request is still pending. Say no to cancel it or repeat your request.",
        "hi": "नया अनुरोध समझ नहीं पाया। पिछला अनुरोध अभी लंबित है। उसे रद्द करने के लिए नहीं कहें या अपना अनुरोध दोहराएँ।",
        "te": "కొత్త అభ్యర్థన అర్థం కాలేదు. మునుపటి అభ్యర్థన ఇంకా పెండింగ్‌లో ఉంది. రద్దు చేయడానికి కాదు అని చెప్పండి లేదా మీ అభ్యర్థనను మళ్లీ చెప్పండి.",
    },
    "model": {
        "en": "I couldn't understand that request right now. Try a simple search like “show rice” or use the catalog.",
        "te": "ప్రస్తుతం మీ అభ్యర్థనను అర్థం చేసుకోలేకపోయాను. “బియ్యం చూపు” అని అడగండి లేదా ఉత్పత్తుల జాబితా చూడండి.",
        "hi": "अभी आपका अनुरोध समझ नहीं पाया। “चावल दिखाओ” कहें या कैटलॉग देखें।",
    },
    "catalog": {
        "en": "I couldn't load the product catalog. Please try again in a moment.",
        "te": "ఉత్పత్తుల జాబితా అందుబాటులో లేదు. కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
        "hi": "उत्पादों की सूची अभी उपलब्ध नहीं है। थोड़ी देर बाद फिर कोशिश करें।",
    },
    "uncertain": {
        "en": "I couldn't verify the result. Check your orders before trying again. I didn't repeat the action.",
        "te": "ఫలితాన్ని నిర్ధారించలేకపోయాను. మళ్లీ ప్రయత్నించే ముందు మీ ఆర్డర్లు చూడండి. ఈ చర్యను మళ్లీ చేయలేదు.",
        "hi": "मैं नतीजे की पुष्टि नहीं कर पाया। फिर से कोशिश करने से पहले अपने ऑर्डर देखें। मैंने कार्रवाई नहीं दोहराई।",
    },
    "feedback": {
        "en": "I couldn't verify whether your feedback was saved. You can continue shopping.",
        "te": "మీ అభిప్రాయం నమోదైందో లేదో నిర్ధారించలేకపోయాను. మీరు షాపింగ్ కొనసాగించవచ్చు.",
        "hi": "मैं पुष्टि नहीं कर पाया कि आपकी राय दर्ज हुई या नहीं। आप खरीदारी जारी रख सकते हैं।",
    },
    "other": {
        "en": "I couldn't complete that request. Please try again shortly.",
        "te": "అభ్యర్థనను పూర్తి చేయలేకపోయాను. కాసేపటి తర్వాత మళ్లీ ప్రయత్నించండి.",
        "hi": "आपका अनुरोध पूरा नहीं हो सका। थोड़ी देर बाद फिर कोशिश करें।",
    },
}


class RecoveryAgent:
    name = "recovery_agent"
    _read_only = {"catalog_agent", "recommendation_agent"}
    _order_actions = {"checkout_agent", "confirmation_agent", "returns_agent", "order_tracking_agent"}

    @staticmethod
    def classify(error: Exception) -> str:
        if isinstance(error, LLMUnavailableError):
            return "model"
        if isinstance(error, (TimeoutError, ConnectionError, BlockingIOError)):
            return "transient"
        if isinstance(error, RepositoryBusy):
            return "transient"
        if isinstance(error, (OSError, RepositoryError, ValueError)):
            return "tool"
        return "unexpected"

    def run(
        self, *, failed_agent: str, failure_kind: str, attempts: int, language: str,
        transcript: str = "", pending_action: dict | None = None,
    ) -> RecoveryDecision:
        """Retry transient reads once. A failed planner may only fall back to a local read."""
        pending_approval = (pending_action or {}).get("type") in APPROVAL_TOOLS
        if attempts == 0 and not pending_approval:
            if failed_agent in self._read_only and failure_kind == "transient":
                return RecoveryDecision("retry")
            if failed_agent == "llm_supervisor" and failure_kind == "model":
                try:
                    intent = self._local_intent(transcript)
                    if intent:
                        AgentActionSchema.model_validate(intent.planned_action)
                except (ValueError, OverflowError):
                    # Out-of-range spoken numbers must not break the recovery path.
                    intent = None
                if intent:
                    return RecoveryDecision("fallback", intent=intent)

        if failed_agent == "llm_supervisor" and pending_approval:
            reason = "pending"
        elif failed_agent in self._order_actions or pending_approval:
            reason = "uncertain"
        elif failed_agent == "feedback_agent":
            reason = "feedback"
        elif failure_kind == "model":
            reason = "model"
        elif failed_agent in self._read_only:
            reason = "catalog"
        else:
            reason = "other"
        messages = _MESSAGES[reason]
        return RecoveryDecision("stop", message=messages.get(language, messages["en"]))

    @staticmethod
    def _local_intent(transcript: str) -> Intent | None:
        """Only handle explicit browsing commands when the supervisor is unavailable."""
        text = " ".join(transcript.strip(" .?!।").split())
        if re.search(
            r"\b(?:orders?|buy|checkout|confirm|cancel|return|delete|remove|pay|track|reorder)\b"
            r"|ऑर्डर|खरीद|रद्द|हटा|वापस|भुगतान|ఆర్డర్|కొనాలి|రద్దు|తొలగించ|రిటర్న్|చెల్లింపు",
            text, re.IGNORECASE,
        ):
            return None
        recommendation = IntentService.direct_recommendation(text)
        if recommendation:
            return recommendation
        match = re.fullmatch(
            r"(?:please )?(?:show(?: me)?|find|search(?: for)?) (.+)"
            r"|(?:मुझे )?(.+) (?:दिखाओ|दिखाइए|दिखाएं|दिखाएँ|खोजो)"
            r"|(?:నాకు )?(.+) (?:చూపు|చూపించు|చూపించండి|చూపండి|వెతుకు)",
            text, re.IGNORECASE,
        )
        if not match:
            return None
        query = next(group for group in match.groups() if group)
        budget = IntentService._max_price_inr(query)
        if budget is not None:
            query = IntentService.without_budget(query)
        return Intent(
            "search", query=query, max_price_inr=budget, agent_plan=("catalog_agent",),
            planned_action={"tool_name": "search_products", "query": query, "max_price_inr": budget},
        )
