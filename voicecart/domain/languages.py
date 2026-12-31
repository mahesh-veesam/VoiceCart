"""Display names and native labels for supported VoiceCart languages."""

import re

LANGUAGE_NAMES = {
    "en": "English",
    "te": "Telugu",
    "hi": "Hindi",
}

LANGUAGE_LABELS = {
    "en": "English",
    "te": "తెలుగు",
    "hi": "हिन्दी",
}


def voice_language_command(text: str) -> str | None:
    """Return a requested UI language for explicit spoken language-change commands."""
    phrase = text.casefold().strip()
    english_action = bool(re.search(r"\b(switch|change|set|use|speak|talk)\b", phrase))
    native_action = any(
        word in phrase
        for word in (
            "మాట్లాడు", "మాట్లాడండి", "చెప్పు", "చెప్పండి",
            "बोलो", "बोलिए", "बात करो", "बात कीजिए", "बोलना",
            "maatlaadu", "matladu", "matladandi", "bolo", "boliye", "baat karo",
        )
    )
    if any(word in phrase for word in ("తెలుగు", "तेलुगु")) or re.search(r"\btelugu\b", phrase):
        if english_action or native_action:
            return "te"
    if any(word in phrase for word in ("हिंदी", "हिन्दी")) or re.search(r"\bhindi\b", phrase):
        if english_action or native_action:
            return "hi"
    if re.search(r"\benglish\b", phrase) or any(
        word in phrase for word in ("ఇంగ్లీష్", "ఆంగ్లం", "इंग्लिश", "अंग्रेज़ी", "अंग्रेजी")
    ):
        if english_action or native_action:
            return "en"
    if phrase in {"english", "hindi", "हिंदी", "हिन्दी", "తెలుగు", "telugu", "तेलुगु"}:
        if phrase in {"hindi", "हिंदी", "हिन्दी"}:
            return "hi"
        if phrase in {"తెలుగు", "telugu", "तेलुगु"}:
            return "te"
        return "en"
    return None


def remaining_request_after_language_command(text: str) -> str:
    """Keep a shopping request spoken in the same turn as a language switch."""
    targets = r"(?:English|Hindi|Hind[ií]|हिंदी|हिन्दी|Telugu|तेलुगु|తెలుగు)"
    patterns = (
        rf"^\s*(?:please\s+)?(?:switch|change|set|use|speak|talk)(?:\s+(?:the\s+)?language)?\s+(?:(?:to|in)\s+)?{targets}",
        r"^\s*(?:हिंदी|हिन्दी)\s+में\s+(?:बोलो|बोलिए|बात करो)",
        r"^\s*(?:अंग्रेज़ी|अंग्रेजी|इंग्लिश|ఇంగ్లీష్|ఆంగ్లం)\s+(?:में|లో)\s+(?:बोलो|बोलिए|बात करो|మాట్లాడు|మాట్లాడండి)",
        r"^\s*(?:Hindi|Telugu|English)\s+(?:mein|lo)\s+(?:bolo|boliye|baat karo|maatlaadu|matladu|matladandi)",
        r"^\s*తెలుగు(?:\s+లో|లో)\s+(?:మాట్లాడు|మాట్లాడండి)",
    )
    for pattern in patterns:
        match = re.match(pattern, text, flags=re.IGNORECASE)
        if match:
            remainder = text[match.end():]
            remainder = re.sub(r"^\s*(?:and|then|और|మరియు)\s+", "", remainder, flags=re.IGNORECASE)
            remainder = re.sub(r"^(?:please|now)\s*[, ]*", "", remainder, flags=re.IGNORECASE)
            remainder = re.sub(r"\s+(?:please|now)\s*$", "", remainder, flags=re.IGNORECASE)
            return remainder.strip(" ,।")
    return ""
