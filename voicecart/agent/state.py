"""Typed LangGraph state for one VoiceCart turn."""

from typing import Any, TypedDict

from voicecart.agent.agents.context import Selection, StepResult
from voicecart.domain.models import Intent


class VoiceCartState(TypedDict, total=False):
    conversation_id: str
    user_id: str
    language: str
    transcript: str
    history: list[dict[str, str]]
    corrected_transcript: str
    transcript_correction: str
    request_source: str
    model_choice: str
    intent: Intent
    step_index: int
    agent_replies: list[str]
    pending_action: dict[str, Any] | None
    observation: StepResult
    candidate_ids: tuple[str, ...]
    selection: Selection | None
    replans: int
    retries: int
    replan_reason: str
    failed_agent: str
    failure_kind: str
    next_agent: str
