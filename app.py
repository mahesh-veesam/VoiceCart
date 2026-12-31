"""VoiceCart Streamlit entry point."""

import streamlit as st
from dotenv import load_dotenv

from voicecart.bootstrap import build_assistant
from voicecart.config.settings import load_settings
from voicecart.services.firebase_auth_service import FirebaseAuthService
from voicecart.ui.account import initialize_session, require_account
from voicecart.ui.conversation import render_conversation
from voicecart.ui.sidebar import render_sidebar
from voicecart.ui.storefront import render_catalog, render_header
from voicecart.ui.theme import apply_theme


@st.cache_resource
def get_assistant(settings):
    return build_assistant(settings)


def main() -> None:
    load_dotenv()
    settings = load_settings()
    st.set_page_config(page_title="VoiceCart", page_icon="🛍️", layout="wide", initial_sidebar_state="collapsed")
    auth = FirebaseAuthService()
    account = require_account(auth)
    assistant = get_assistant(settings)
    initialize_session(assistant.repository, account["uid"])
    apply_theme()
    language = render_header()
    try:
        products = [vars(item) for item in assistant.catalog.list_products()]
    except (OSError, ValueError):
        products = []
        st.error("The product catalog could not be loaded. Check the configured dataset.")
    speed, updates = render_sidebar(account, auth, assistant.repository, language, products)
    suggestion = render_catalog(products, language)
    render_conversation(assistant, account["uid"], language, suggestion, speed, updates, settings.speech_enabled)


if __name__ == "__main__":
    main()
