"""LangGraph workflow for one bounded, customer-scoped shopping turn."""

import logging
from time import perf_counter
from typing import Any

from langgraph.graph import END, START, StateGraph

from voicecart.agent.agents import (
    CatalogAgent, CheckoutAgent, ClarificationAgent, ConfirmationAgent, FeedbackAgent,
    OrderTrackingAgent, PlanningAgent, RecommendationAgent, RecoveryAgent,
    ReflectionAgent, ReplanningAgent, ReturnsAgent,
)
from voicecart.agent.agents.context import AgentContext, AgentServices
from voicecart.domain.messages import message
from voicecart.agent.agents.transcript_correction_agent import TranscriptCorrectionAgent
from voicecart.agent.state import VoiceCartState
from voicecart.prompts.history import model_history
from voicecart.services.intent_service import APPROVAL_TOOLS


logger = logging.getLogger(__name__)


class ConversationGraph:
    """The compiled graph is shared. All customer data and counters belong to one invocation."""

    def __init__(self, services: AgentServices):
        self.services = services
        self.transcript_correction_agent = TranscriptCorrectionAgent(services)
        self.planner = PlanningAgent()
        self.reflection = ReflectionAgent()
        self.replanner = ReplanningAgent()
        self.recovery = RecoveryAgent()
        specialists = (
            CatalogAgent(), RecommendationAgent(), CheckoutAgent(), OrderTrackingAgent(),
            ReturnsAgent(), FeedbackAgent(), ConfirmationAgent(), ClarificationAgent(),
        )
        self.specialists = {agent.name: agent for agent in specialists}
        workflow = StateGraph(VoiceCartState)

        def register(name, handler, destinations):
            workflow.add_node(name, self._guarded(name, handler))
            workflow.add_conditional_edges(
                name, self._route,
                {target: target for target in (*destinations, self.recovery.name)},
            )

        workflow.add_edge(START, "load_conversation")
        register("load_conversation", self._load, [self.transcript_correction_agent.name])
        register(self.transcript_correction_agent.name, self._correct, ["llm_supervisor"])
        register("llm_supervisor", self._supervise, [self.planner.name])
        register(self.planner.name, self._plan, [*self.specialists, END])
        for name in self.specialists:
            register(name, self._act, [self.reflection.name])
        register(self.reflection.name, self._evaluate, [
            "checkout_agent", "recommendation_agent", self.replanner.name, END,
        ])
        register(self.replanner.name, self._replan, ["recommendation_agent", "clarification_agent"])
        workflow.add_node(self.recovery.name, self._recover)
        workflow.add_conditional_edges(self.recovery.name, self._route, [
            self.planner.name, "catalog_agent", "recommendation_agent", END,
        ])
        self.compiled = workflow.compile()

    @staticmethod
    def _route(state: VoiceCartState) -> str:
        return state["next_agent"]

    def _guarded(self, name, handler):
        def run(state: VoiceCartState) -> dict[str, Any]:
            started = perf_counter()
            try:
                return handler(state)
            except Exception as error:
                kind = self.recovery.classify(error)
                logger.warning("voicecart_stage=%s failure=%s error_type=%s", name, kind, type(error).__name__)
                return {"failed_agent": name, "failure_kind": kind, "next_agent": self.recovery.name}
            finally:
                logger.info("voicecart_stage=%s duration_ms=%d", name, round((perf_counter() - started) * 1000))

        return run

    def _load(self, state: VoiceCartState) -> dict:
        pending = self.services.repository.begin_turn(
            state["conversation_id"], state["user_id"], state["language"],
        )
        history = self.services.repository.get_messages(
            state["conversation_id"], state["user_id"], limit=11,
        )
        return {
            "history": model_history(history, state["transcript"]),
            "pending_action": pending, "step_index": 0, "agent_replies": [], "candidate_ids": (), "selection": None,
            "replans": 0, "retries": 0, "next_agent": self.transcript_correction_agent.name,
        }

    def _correct(self, state: VoiceCartState) -> dict:
        return {**self.transcript_correction_agent.run(state), "next_agent": "llm_supervisor"}

    def _supervise(self, state: VoiceCartState) -> dict:
        pending = state["pending_action"]
        text = state["transcript"]
        if (pending or {}).get("type") not in APPROVAL_TOOLS:
            text = state.get("corrected_transcript") or text
        intent = self.services.intents.extract(text, pending, state.get("model_choice", "auto"), state["history"])
        return {
            "intent": intent, "next_agent": self.planner.name,
            "transcript_correction": state.get("transcript_correction") or intent.transcript_correction,
        }

    def _plan(self, state: VoiceCartState) -> dict:
        pending = state["pending_action"]
        intent = self.planner.run(state["intent"], pending, state["transcript"])
        if pending:
            keep = (
                intent.name in {"confirm", "cancel", "clarify"}
                or (pending.get("type") == "feedback" and intent.name == "feedback")
            )
            if pending.get("type") == "selection" and (intent.planned_action or {}).get("reason") == "cancelled":
                keep = False
            if not keep:
                # Supersede only the request seen at turn start, never a newer quote.
                if not self.services.repository.consume_pending_action(
                    state["conversation_id"], state["user_id"], pending,
                ):
                    reply = message(state["language"], "pending_changed")
                    return {"agent_replies": [reply], "next_agent": END}
                if pending.get("type") == "purchase":
                    self.services.commerce.release_quote(pending["quote_id"], state["user_id"])
                pending = None
        return {"intent": intent, "pending_action": pending, "next_agent": intent.agent_plan[0]}

    def _act(self, state: VoiceCartState) -> dict:
        intent = state["intent"]
        index = state["step_index"]
        agent = self.specialists[intent.agent_plan[index]]
        context = AgentContext(
            services=self.services, intent=intent, transcript=state["transcript"],
            conversation_id=state["conversation_id"], user_id=state["user_id"],
            language=state["language"], model_choice=state.get("model_choice", "auto"),
            pending_action=state["pending_action"],
            planned_action=intent.planned_action if index == 0 else None,
            prior_agent_results=tuple(state["agent_replies"]), candidate_ids=state["candidate_ids"],
            selection=state["selection"],
        )
        return {"observation": agent.execute(context), "next_agent": self.reflection.name}

    def _evaluate(self, state: VoiceCartState) -> dict:
        result = state["observation"]
        intent, index = state["intent"], state["step_index"]
        verdict = self.reflection.run(intent, index, result)
        logger.info(
            "voicecart_stage=reflection agent=%s decision=%s reason=%s",
            intent.agent_plan[index], verdict.decision, verdict.reason,
        )
        replies = state["agent_replies"]
        update = {"agent_replies": [*replies, result.reply] if result.reply else replies, "next_agent": END}
        if result.product_ids and (
            verdict.decision == "select_product" or intent.agent_plan[index] == "recommendation_agent"
        ):
            # Store only offered IDs and constraints, never the model's proposed next tool.
            offered = self.services.repository.offer_pending_action(
                state["conversation_id"], state["user_id"], state["language"],
                {
                    "type": "selection", "product_ids": list(result.product_ids),
                    "purchase": intent.name == "purchase", "quantity": intent.quantity,
                    "requested_weight_g": intent.requested_weight_g, "max_price_inr": intent.max_price_inr,
                },
            )
            if not offered:
                return {"agent_replies": [message(state["language"], "pending_changed")], "next_agent": END}
        if verdict.decision == "continue":
            update.update(
                step_index=index + 1, candidate_ids=result.product_ids, selection=result.selection,
                next_agent=intent.agent_plan[index + 1],
            )
        elif verdict.decision != "finish" and state["replans"] < self.replanner.max_replans:
            update.update(replan_reason=verdict.decision, next_agent=self.replanner.name)
        return update

    def _replan(self, state: VoiceCartState) -> dict:
        request = state["observation"].request or state["intent"]
        intent = self.replanner.run(request, state["replan_reason"])
        return {
            "intent": intent, "step_index": 0, "candidate_ids": (), "selection": None,
            "replans": state["replans"] + 1, "next_agent": intent.agent_plan[0],
        }

    def _recover(self, state: VoiceCartState) -> dict:
        decision = self.recovery.run(
            failed_agent=state["failed_agent"], failure_kind=state["failure_kind"],
            attempts=state.get("retries", 0), language=state["language"],
            transcript=state["transcript"], pending_action=state.get("pending_action"),
        )
        logger.info("voicecart_stage=recovery agent=%s action=%s", state["failed_agent"], decision.action)
        if decision.action == "retry":
            return {"retries": 1, "next_agent": state["failed_agent"]}
        if decision.action == "fallback":
            # The local fallback goes through the same checks as a model-generated proposal.
            return {"intent": decision.intent, "next_agent": self.planner.name}
        return {"agent_replies": [*state.get("agent_replies", []), decision.message], "next_agent": END}

    def invoke(self, **state) -> str:
        result = self.compiled.invoke(state, config={"recursion_limit": 24})
        reply = "\n\n".join(result["agent_replies"])
        correction = result.get("transcript_correction", "").strip()
        if correction:
            prefix = message(state["language"], "transcript_correction", corrected=correction)
            return prefix + "\n\n" + reply
        return reply
