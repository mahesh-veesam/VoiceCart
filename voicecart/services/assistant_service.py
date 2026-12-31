"""Application entry points for a recorded chat or a single agent turn."""

from voicecart.agent.agents.context import AgentServices
from voicecart.agent.graph import ConversationGraph
from voicecart.config.settings import Settings, load_settings
from voicecart.domain.messages import MESSAGES as MESSAGES
from voicecart.integrations.fake_product_api import FakeDatasetCatalog
from voicecart.integrations.mock_payment import MockPaymentProvider
from voicecart.integrations.ports import CatalogPort, PaymentProviderPort
from voicecart.repositories.ports import ShopperRepository
from voicecart.services.commerce_service import CommerceService
from voicecart.services.intent_service import IntentService
from voicecart.services.llm_service import AgentLLMService


class AssistantService:
    def __init__(
        self, repository: ShopperRepository, settings: Settings | None = None,
        catalog: CatalogPort | None = None, payment_provider: PaymentProviderPort | None = None,
        *, llms: AgentLLMService | None = None,
    ):
        self.settings = settings or load_settings()
        self.repository = repository
        self.catalog = catalog or FakeDatasetCatalog(self.settings.product_dataset_path)
        self.commerce = CommerceService(repository, self.catalog)
        self.payments = payment_provider or MockPaymentProvider()
        self.llms = llms or AgentLLMService(self.settings)
        self.intents = IntentService(self.llms)
        self.graph = ConversationGraph(AgentServices(
            repository, self.catalog, self.commerce, self.payments, self.llms, self.intents,
        ))

    def chat(
        self, text: str, conversation_id: str, user_id: str, language: str,
        model_choice: str = "auto", request_source: str = "text",
    ) -> str:
        """Persist the two messages around a turn for interactive clients."""
        self.repository.save_message(conversation_id, user_id, "user", text)
        reply = self.handle(text, conversation_id, user_id, language, model_choice, request_source)
        self.repository.save_message(conversation_id, user_id, "assistant", reply)
        return reply

    def handle(
        self,
        text: str,
        conversation_id: str,
        user_id: str,
        language: str,
        model_choice: str = "auto",
        request_source: str = "text",
    ) -> str:
        self.llms.reset_turn()
        return self.graph.invoke(
            transcript=text,
            conversation_id=conversation_id,
            user_id=user_id,
            language=language,
            model_choice=model_choice,
            request_source=request_source,
        )
