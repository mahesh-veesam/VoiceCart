"""Feedback specialist directing users to the consented feedback form."""

from voicecart.domain.messages import message
from voicecart.agent.agents.base import SpecialistAgent
from voicecart.agent.agents.context import AgentContext
from voicecart.prompts.specialists import feedback_prompt
from voicecart.schemas.intent import FeedbackSubmissionSchema
from voicecart.domain.languages import LANGUAGE_NAMES


class FeedbackAgent(SpecialistAgent):
    name = "feedback_agent"

    def run(self, context: AgentContext) -> str:
        services = context.services
        action = self.choose_tool(context, {
            "collect_feedback": "Ask for a 1-to-5 rating and optional comment after the shopping task.",
            "record_feedback": "Extract and save the voluntary rating and comment the user just provided.",
            "clarify": "Ask the user to give a rating or decline/skip (including Hindi 'छोड़ें').",
        })
        if not context.pending_action or context.pending_action.get("type") != "feedback":
            if action.tool_name == "clarify":
                return self.respond(context, action.reason or message(context.language, "feedback_prompt"))
            if not services.repository.offer_pending_action(
                context.conversation_id, context.user_id, context.language,
                {"type": "feedback"},
            ):
                return message(context.language, "pending_changed")
            return self.respond(context, message(context.language, "feedback_prompt"))

        if action.tool_name != "record_feedback":
            return self.respond(context, action.reason or message(context.language, "feedback_prompt"))

        language_name = LANGUAGE_NAMES.get(context.language, "English")
        submission = services.llms.invoke_structured(
            feedback_prompt(language_name, context.transcript),
            FeedbackSubmissionSchema,
            context.model_choice,
        )
        if not submission.skip and submission.rating is None:
            return message(context.language, "feedback_prompt")
        if not services.repository.finish_feedback(
            context.conversation_id, context.user_id, context.pending_action,
            None if submission.skip else submission.rating, submission.comment,
        ):
            return message(context.language, "pending_changed")
        return message(context.language, "feedback_skip" if submission.skip else "feedback_thanks")
