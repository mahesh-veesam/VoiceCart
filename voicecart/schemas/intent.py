"""Validated intent shape returned by intent extraction."""

from typing import Literal

from pydantic import BaseModel, Field

from voicecart.domain.models import IntentName


class AgentActionSchema(BaseModel):
    tool_name: Literal[
        "search_products", "compare_products", "recommend_products", "prepare_order_quote", "lookup_order",
        "list_recent_orders", "reorder_last_order",
        "delete_order_detail",
        "check_return_eligibility", "collect_feedback", "record_feedback",
        "confirm_purchase", "confirm_return", "confirm_delete", "cancel_action", "clarify",
    ]
    query: str = Field(default="", description="The product or order details needed by the selected tool.")
    quantity: int = Field(default=1, ge=1, le=20)
    requested_weight_g: int | None = Field(
        default=None, ge=1, le=200_000,
        description="Requested total product weight converted to grams; null when the user specifies a number of packs/items instead.",
    )
    max_price_inr: int | None = Field(
        default=None, ge=1, le=10_000_000,
        description="Maximum acceptable price in INR when the user requests a budget filter.",
    )
    order_id: str = Field(default="", description="Order identifier when the user provided one.")
    order_selector: Literal["latest", "unspecified"] = Field(
        default="unspecified",
        description="Use latest only when the user explicitly requests the last/latest order; otherwise unspecified.",
    )
    reason: str = Field(default="", description="Short explanation if clarification is required.")


class IntentSchema(BaseModel):
    intent: IntentName
    transcript_correction: str = Field(
        default="",
        description="Corrected full request only when a likely speech-recognition error materially changes the meaning; otherwise empty.",
    )
    query: str = Field(default="", description="Product name or search phrase, without the command")
    quantity: int = Field(
        default=1, ge=1, le=20,
        description="Number of packages/items, not kilograms or grams. For a weight request, default to one package and use requested_weight_g.",
    )
    requested_weight_g: int | None = Field(
        default=None, ge=1, le=200_000,
        description="Requested total weight in grams, such as 5000 for five kilograms. Null when no weight was requested.",
    )
    max_price_inr: int | None = Field(
        default=None, ge=1, le=10_000_000,
        description="Maximum acceptable price in INR when the user requests a budget filter.",
    )
    agent_plan: list[Literal["catalog_agent", "recommendation_agent", "checkout_agent", "order_tracking_agent", "returns_agent", "feedback_agent", "confirmation_agent", "clarification_agent"]] = Field(
        min_length=1, max_length=4,
        description="Specialists to call in order for a request with multiple steps.",
    )
    first_action: AgentActionSchema = Field(
        description="Tool choice and arguments for the first specialist in agent_plan. Choose only a tool listed for that specialist.",
    )


class AgentReplySchema(BaseModel):
    reply: str = Field(description="A concise user-facing reply based only on the supplied tool result.")


class TranscriptCorrectionSchema(BaseModel):
    corrected_text: str = Field(
        default="",
        description="The full corrected request when context makes a likely speech-recognition correction clear; otherwise return the original request unchanged.",
    )


class FeedbackSubmissionSchema(BaseModel):
    rating: int | None = Field(default=None, ge=1, le=5, description="A rating from 1 through 5, if stated.")
    comment: str = Field(default="", description="The user's optional feedback comment.")
    skip: bool = Field(default=False, description="True if the user declines or skips feedback.")
