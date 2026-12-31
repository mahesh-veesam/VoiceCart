"""Text-to-speech adapter for English, Telugu, and Hindi replies."""

from io import BytesIO
from voicecart.domain.models import Language
from voicecart.integrations.ports import TextToSpeechPort


LANGUAGE_CODES = {"en": "en", "te": "te", "hi": "hi"}


class GoogleTextToSpeech(TextToSpeechPort):
    """Internet-backed gTTS adapter; generated audio is returned without persistence."""

    def synthesize(self, text: str, language: Language) -> bytes:
        try:
            from gtts import gTTS
        except ImportError as error:
            raise RuntimeError("Install gTTS to enable spoken replies.") from error
        if language not in LANGUAGE_CODES:
            raise RuntimeError("Speech synthesis is not configured for this language.")
        output = BytesIO()
        gTTS(text=text, lang=LANGUAGE_CODES[language], timeout=(4, 10)).write_to_fp(output)
        return output.getvalue()
