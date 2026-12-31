"""Model instructions for speech correction, specialist choices and feedback."""

from voicecart.domain.models import Intent


def correction_prompt(original: str, language: str, recent_context: str) -> str:
    return f"""You are VoiceCart's speech-transcript correction agent. The user's voice was transcribed as:
{original}

The user is speaking {language}. Use the VoiceCart shopping context and recent conversation to repair likely speech-to-text mistakes. This app can search products, prepare orders, list or track orders, help with returns, and collect feedback. Return the complete corrected request only when a likely transcription error changes the meaning and context makes the intended request clear. Otherwise return the original sentence unchanged. Preserve the user's language, product names, quantities, prices, and requested action. Do not invent details.

Examples:
- "show me recent calls" -> "show me recent orders" (recent-history requests in a shopping app refer to orders, not phone calls)
- "can you show me recent dollars" -> "can you show me recent orders"
- "show calls headset products" -> keep the original (calls may be part of a product query)
- "show recent orders" -> keep the original

Recent conversation:
{recent_context}

Return the corrected full sentence in corrected_text. If no correction is warranted, return the original sentence exactly."""


def feedback_prompt(language_name: str, transcript: str) -> str:
    return (
        f"Extract voluntary shopping feedback from this {language_name} message. "
        "Set skip=true only if the user declines (including Hindi 'छोड़ें' or 'नहीं'). Do not invent a rating or comment. "
        f"User message: {transcript}"
    )


def reply_prompt(role: str, language_name: str, previous: str, facts: str) -> str:
    return f"""You are the {role.replace('_', ' ')} specialist in a shopping assistant.
Turn the verified tool result below into a clear, friendly, concise reply in {language_name}. If the result contains a list of orders or products, keep every listed entry in the reply.
Preserve all prices, quantities, order IDs, return IDs, statuses, dates, and confirmation requirements exactly.
Do not add facts, claim actions that the result does not state, or remove confirmation or feedback requests.
Prior specialist results for this turn: {previous}
Verified result: {facts}"""


def tool_prompt(
    role: str, intent: Intent, pending_action: dict | None, tools: str, previous: str,
) -> str:
    return f"""You are the {role.replace('_', ' ')} LLM agent. Choose exactly one allowed tool for this turn.
Allowed tools:\n{tools}
User intent: {intent.name}
User request details: {intent.query}
Requested package count: {intent.quantity}
Requested total weight in grams: {intent.requested_weight_g or 'not specified'}
Maximum price in INR: {intent.max_price_inr or 'not specified'}
Pending action: {pending_action or 'none'}
Earlier specialist results: {previous}
Choose the tool that best advances the user's request. Extract query, quantity, order_id, and max_price_inr when relevant. For a budget search, leave query empty when no category is specified. Use search_products for one requested product; use compare_products only when the user explicitly asks to compare multiple products.
Use clarify when required information is missing. Never claim the tool has already been executed."""
