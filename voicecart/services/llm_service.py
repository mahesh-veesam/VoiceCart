"""LLM access for the supervisor and independent task specialists."""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock
from time import perf_counter
from typing import TypeVar

from pydantic import BaseModel

from voicecart.config.settings import Settings

logger = logging.getLogger(__name__)
Schema = TypeVar("Schema", bound=BaseModel)
MODEL_TIMEOUT_SECONDS = 12
LOCAL_MODEL_TIMEOUT_SECONDS = 45


class LLMUnavailableError(RuntimeError):
    """Raised when the selected cloud and local LLMs are unavailable."""


@dataclass
class _Turn:
    model: str = ""


class AgentLLMService:
    """Create independent model calls for the supervisor and each specialist."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._turn: ContextVar[_Turn | None] = ContextVar("voicecart_turn", default=None)
        self._model_lock = Lock()
        self._models = {}

    @property
    def last_model(self) -> str:
        turn = self._turn.get()
        return turn.model if turn else ""

    def reset_turn(self) -> None:
        # LangGraph copies the context into each node. All copies for this
        # invocation share one trace, independent of other Streamlit sessions.
        self._turn.set(_Turn())

    def _model(self, name: str):
        # Only construction is serialized. Network calls can run concurrently.
        with self._model_lock:
            if name not in self._models:
                self._models[name] = self._build_model(name)
            return self._models[name]

    def _build_model(self, name: str):
        if name == "gemini":
            if not self.settings.gemini_api_key:
                raise RuntimeError("Gemini API key is not configured")
            from langchain_google_genai import ChatGoogleGenerativeAI

            model = ChatGoogleGenerativeAI(
                model=self.settings.gemini_model,
                google_api_key=self.settings.gemini_api_key,
                max_output_tokens=512,
                timeout=MODEL_TIMEOUT_SECONDS,
                # This SDK counts the initial attempt. Let our provider loop handle fallback.
                max_retries=1,
            )
        else:
            from httpx import Limits
            from langchain_ollama import ChatOllama

            model_name = self.settings.ollama_models.get(name)
            if not model_name:
                raise RuntimeError(f"Unknown local model choice: {name}")
            model = ChatOllama(
                model=model_name,
                base_url=self.settings.ollama_base_url,
                temperature=0,
                reasoning=False if name == "qwen" else None,
                num_predict=512,
                client_kwargs={
                    "timeout": LOCAL_MODEL_TIMEOUT_SECONDS,
                    "limits": Limits(max_keepalive_connections=0),
                },
            )
        return model

    def _choices(self, choice: str) -> list[str]:
        if choice == "gemini":
            return ["gemini"]
        if choice == "gemini_jarvis":
            return ["gemini", "jarvis"]
        if choice in {"qwen", "jarvis"}:
            return [choice]
        local = "qwen" if self.settings.ollama_models.get("qwen") else "jarvis"
        return ["gemini", local]

    def invoke_structured(
        self, prompt: str, schema: type[Schema], choice: str = "auto", *, local_prompt: str | None = None,
    ) -> Schema:
        for name in self._choices(choice):
            started = perf_counter()
            try:
                runnable = self._model(name).with_structured_output(schema)
                # A slow Ollama token stream can keep resetting its HTTP read timeout.
                options = {} if name == "gemini" else {"stream": False}
                selected_prompt = local_prompt if name != "gemini" and local_prompt else prompt
                value = schema.model_validate(runnable.invoke(selected_prompt, **options))
                turn = self._turn.get()
                if turn is None:
                    turn = _Turn()
                    self._turn.set(turn)
                turn.model = (
                    self.settings.gemini_model if name == "gemini" else self.settings.ollama_models[name]
                )
                logger.info(
                    "voicecart_stage=llm model=%s schema=%s status=ok duration_ms=%d",
                    name,
                    schema.__name__,
                    round((perf_counter() - started) * 1000),
                )
                return value
            except Exception as error:  # network, credentials, missing package, or local runtime
                logger.warning(
                    "voicecart_stage=llm model=%s schema=%s status=failed duration_ms=%d error_type=%s",
                    name,
                    schema.__name__,
                    round((perf_counter() - started) * 1000),
                    type(error).__name__,
                )
        # Provider exceptions can include credentials, prompts or partial customer data.
        raise LLMUnavailableError("No selected model returned a valid response.")

    def active_model(self, choice: str = "auto") -> str:
        return self.last_model or self._choices(choice)[0]
