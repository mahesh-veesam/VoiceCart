"""Choose the adapters for this deployment in one place."""

from voicecart.config.settings import Settings
from voicecart.integrations.fake_product_api import FakeDatasetCatalog
from voicecart.integrations.mock_payment import MockPaymentProvider
from voicecart.repositories.sqlite_repository import SQLiteRepository
from voicecart.services.assistant_service import AssistantService


def build_assistant(settings: Settings) -> AssistantService:
    return AssistantService(
        SQLiteRepository(settings.database_path),
        settings,
        catalog=FakeDatasetCatalog(settings.product_dataset_path),
        payment_provider=MockPaymentProvider(),
    )
