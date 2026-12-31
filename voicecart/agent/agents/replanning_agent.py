"""Replace unsafe or unsuccessful continuations with a small read-only plan."""

from dataclasses import replace

from voicecart.domain.models import Intent


class ReplanningAgent:
    name = "replanning_agent"
    max_replans = 2

    def run(self, request: Intent, reason: str) -> Intent:
        if reason == "alternatives":
            # Keep product, weight, quantity and budget. Never add checkout to
            # this path, even if there is only one possible substitution.
            return replace(
                request, agent_plan=("recommendation_agent",),
                planned_action={"tool_name": "recommend_products"},
            )
        if reason == "select_product":
            return Intent(
                "clarify", agent_plan=("clarification_agent",),
                planned_action={"tool_name": "clarify", "reason": "which_product"},
            )
        raise ValueError("Unsupported replan reason")
