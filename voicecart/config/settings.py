"""Runtime configuration for the local VoiceCart prototype."""

from dataclasses import dataclass, field
import os
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    database_path: Path = ROOT_DIR / "data" / "voicecart.sqlite3"
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str | None = None
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_models: dict[str, str] = field(default_factory=lambda: {"qwen": "qwen3.5:4b", "jarvis": "jarvis:latest"})
    speech_enabled: bool = True
    demo_user_id: str = "demo-user"
    product_dataset_path: Path = ROOT_DIR / "data" / "products.json"


def load_settings() -> Settings:
    """Read settings from environment variables without requiring a .env file."""
    raw_speech = os.getenv("VOICECART_SPEECH_ENABLED", "true").strip().lower()
    product_dataset_path = Path(os.getenv("VOICECART_PRODUCT_DATASET", "data/products.json"))
    if not product_dataset_path.is_absolute():
        product_dataset_path = ROOT_DIR / product_dataset_path
    return Settings(
        database_path=Path(os.getenv("VOICECART_DATABASE_PATH", str(ROOT_DIR / "data" / "voicecart.sqlite3"))),
        gemini_model=os.getenv("VOICECART_GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        ollama_models={
            "qwen": os.getenv("VOICECART_QWEN_MODEL", "qwen3.5:4b"),
            "jarvis": os.getenv("VOICECART_JARVIS_MODEL", "jarvis:latest"),
        },
        speech_enabled=raw_speech not in {"0", "false", "no", "off"},
        demo_user_id=os.getenv("VOICECART_DEMO_USER_ID", "demo-user"),
        product_dataset_path=product_dataset_path,
    )
