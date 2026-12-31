"""Clarification specialist for ambiguous requests and confirmations."""

from voicecart.domain.messages import message
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext


class ClarificationAgent(SpecialistAgent):
    name = "clarification_agent"

    def run(self, context: AgentContext) -> str:
        if (context.pending_action or {}).get("type") in {"purchase", "return", "delete"}:
            return message(context.language, "confirm_clarify")
        action = self.choose_tool(context, {
            "clarify": "Ask a short follow-up question to resolve the user's unclear request.",
        })
        if action.reason in {"which_product", "no_pending_confirmation", "cancelled"}:
            return message(context.language, action.reason)
        return action.reason or message(context.language, "clarify")
