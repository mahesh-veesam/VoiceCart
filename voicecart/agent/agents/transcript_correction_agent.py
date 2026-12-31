"""LLM agent that repairs likely speech-recognition errors before intent routing."""

import logging
from time import perf_counter

from voicecart.agent.agents.context import AgentServices
from voicecart.agent.state import VoiceCartState
from voicecart.prompts.specialists import correction_prompt
from voicecart.schemas.intent import TranscriptCorrectionSchema
from voicecart.services.intent_service import APPROVAL_TOOLS
from voicecart.services.llm_service import LLMUnavailableError
from voicecart.domain.languages import LANGUAGE_NAMES


logger = logging.getLogger(__name__)


class TranscriptCorrectionAgent:
    name = "transcript_correction_agent"

    def __init__(self, services: AgentServices):
        self.services = services

    def run(self, state: VoiceCartState) -> dict[str, str]:
        original = state["transcript"].strip()
        if state.get("request_source") != "voice" or not original:
            return {"corrected_transcript": original, "transcript_correction": ""}

        pending = state.get("pending_action")
        if isinstance(pending, dict) and pending.get("type") in {*APPROVAL_TOOLS, "selection"}:
            # Do not rewrite a product choice or turn uncertainty into consent.
            return {"corrected_transcript": original, "transcript_correction": ""}
        if self.services.intents._confirmation(original) or self.services.intents.direct_recommendation(original):
            return {"corrected_transcript": original, "transcript_correction": ""}

        started = perf_counter()
        try:
            recent_context = "\n".join(
                f"{message['role']}: {message['content']}" for message in state["history"][-8:]
            ) or "No earlier conversation."
            language = LANGUAGE_NAMES.get(state.get("language"), "English")
            prompt = correction_prompt(original, language, recent_context)
            result = self.services.llms.invoke_structured(
                prompt, TranscriptCorrectionSchema, state.get("model_choice", "auto")
            )
            corrected = result.corrected_text.strip() or original
        except LLMUnavailableError:
            logger.warning("voicecart_stage=transcript_correction status=unavailable; using raw transcript")
            corrected = original
        finally:
            logger.info(
                "voicecart_stage=transcript_correction duration_ms=%d",
                round((perf_counter() - started) * 1000),
            )

        changed = corrected.casefold().strip() != original.casefold().strip()
        logger.info("voicecart_stage=transcript_correction applied=%s", changed)
        return {
            "corrected_transcript": corrected,
            "transcript_correction": corrected if changed else "",
        }
