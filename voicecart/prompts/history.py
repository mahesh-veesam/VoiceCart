"""Build one bounded context for correction and routing, leaving saved chat intact."""

import re

from voicecart.domain.messages import MESSAGES


_IMAGE = re.compile(r"!\[[^\]]*\]\(https?://[^)\s]+\)")
_QUOTE_STARTS = tuple(copy["quote"].split("{item}")[0] for copy in MESSAGES.values())


def model_history(messages: list[dict], transcript: str) -> list[dict[str, str]]:
    # The current request has its own field in each prompt.
    if messages and messages[-1]["role"] == "user" and messages[-1]["content"] == transcript:
        messages = messages[:-1]
    result = []
    for row in messages[-10:]:
        content = row["content"]
        if row["role"] == "assistant":
            # Quotes include the saved address and payment method. The supervisor
            # only needs to know that a quote was offered.
            if any(prefix in content for prefix in _QUOTE_STARTS):
                content = "A checkout quote was presented for confirmation."
            else:
                content = _IMAGE.sub("", content)
        result.append({"role": row["role"], "content": content.strip()[:1200]})
    return result
