"""Base contract for focused VoiceCart task agents."""

from abc import ABC, abstractmethod
import logging

from voicecart.agent.agents.context import AgentContext, StepResult
from voicecart.domain.languages import LANGUAGE_NAMES
from voicecart.prompts.specialists import reply_prompt, tool_prompt
from voicecart.schemas.intent import AgentActionSchema, AgentReplySchema
from voicecart.services.llm_service import LLMUnavailableError


logger = logging.getLogger(__name__)


class SpecialistAgent(ABC):
    name: str

    @abstractmethod
    def run(self, context: AgentContext) -> str:
        """Handle one business task and return a user-facing reply."""

    def execute(self, context: AgentContext) -> StepResult:
        """Terminal specialists only need a reply. Discovery and checkout also report outcomes."""
        return StepResult(self.run(context))

    def respond(self, context: AgentContext, facts: str) -> str:
        """Use this specialist's own LLM call to phrase verified tool results."""
        if self.name in {"checkout_agent", "returns_agent", "confirmation_agent"}:
            return facts
        previous = "\n".join(context.prior_agent_results) or "none"
        language = LANGUAGE_NAMES.get(context.language, LANGUAGE_NAMES["en"])
        prompt = reply_prompt(self.name, language, previous, facts)
        try:
            return context.services.llms.invoke_structured(
                prompt, AgentReplySchema, context.model_choice,
            ).reply.strip() or facts
        except LLMUnavailableError:
            return facts

    def choose_tool(self, context: AgentContext, available_tools: dict[str, str]):
        planned = context.planned_action
        if planned and planned.get("tool_name") in available_tools:
            logger.info(
                "voicecart_stage=agent_tool_plan agent=%s source=supervisor",
                self.name,
            )
            return AgentActionSchema.model_validate(planned)
        tools = "\n".join(f"- {name}: {description}" for name, description in available_tools.items())
        previous = "\n".join(context.prior_agent_results) or "none"
        prompt = tool_prompt(self.name, context.intent, context.pending_action, tools, previous)
        action = context.services.llms.invoke_structured(prompt, AgentActionSchema, context.model_choice)
        if action.tool_name not in available_tools:
            return AgentActionSchema(tool_name="clarify", reason="I need a little more information.")
        return action
