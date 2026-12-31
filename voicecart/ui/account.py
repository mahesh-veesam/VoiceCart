"""Authenticate before loading any shopper data."""

import streamlit as st

from voicecart.repositories.ports import ShopperRepository
from voicecart.services.firebase_auth_service import FirebaseAuthError, FirebaseAuthService
from voicecart.ui.firebase_auth_control import firebase_auth_control


def reset_shopper_session():
    """Keep transient recommendations, confirmations and voice input with their owner."""
    for key in (
        "firebase_account", "conversation_owner", "conversation_id", "pending_voice_request",
        "tts_failed", "history_clear_failed", "chat_error",
        "voice_processing", "last_voice_event", "speech_audio", "speech_id", "last_model",
        "confirm_delete_demo_order_id", "demo_order_delete_notice", "feedback_consent",
        "feedback_rating", "feedback_comment", "store_query", "store_category", "product_limit",
        "storefront-search-input", "voice_language_choice_pending", "voice_language_change_notice",
        "storefront-category-en", "storefront-category-hi", "storefront-category-te",
    ):
        st.session_state.pop(key, None)


def require_account(firebase_auth: FirebaseAuthService) -> dict:
    account = st.session_state.get("firebase_account")
    if not firebase_auth.configured:
        st.title("🛍️ VoiceCart")
        st.subheader("Connect Firebase Authentication")
        st.error("Firebase is not configured yet. Add the following settings before signing in:")
        for missing_setting in firebase_auth.missing_configuration:
            st.code(missing_setting)
        st.caption("See the Firebase setup instructions in README.md. No account passwords are stored by VoiceCart.")
        st.stop()

    if account:
        with st.sidebar:
            with st.container(key="account-card"):
                with st.expander(f"👤 {account['name']}", expanded=False):
                    st.write(f"**{account['name']}**")
                    st.markdown(f"Role: **{account['role'].title()}**")
                    if account.get("created_at"):
                        st.caption(f"Member since {account['created_at'][:10]}")
                    firebase_event = firebase_auth_control(firebase_auth.client_config, key="firebase-auth")
    else:
        st.title("🛍️ VoiceCart")
        st.subheader("Sign in to your account")
        st.caption("Email/password and Google sign-in are handled by Firebase Authentication.")
        firebase_event = firebase_auth_control(firebase_auth.client_config, key="firebase-auth")

    if firebase_event and firebase_event.get("eventId") != st.session_state.get("last_firebase_event_id"):
        st.session_state.last_firebase_event_id = firebase_event.get("eventId")
        if firebase_event.get("type") == "token":
            try:
                verified_account = firebase_auth.verify_id_token(firebase_event.get("id_token", ""))
            except FirebaseAuthError as error:
                reset_shopper_session()
                st.error(str(error))
            else:
                current_account = st.session_state.get("firebase_account")
                if not current_account or current_account.get("uid") != verified_account["uid"]:
                    reset_shopper_session()
                    st.session_state.firebase_account = verified_account
                    st.rerun()
                st.session_state.firebase_account = verified_account
        elif firebase_event.get("type") == "signed_out":
            reset_shopper_session()
            st.rerun()

    account = st.session_state.get("firebase_account")
    if not account:
        st.info("Sign in or create an account using the Firebase controls above.")
        st.stop()
    return account


def initialize_session(repository: ShopperRepository, user_id: str) -> None:
    if st.session_state.get("conversation_owner") != user_id or "conversation_id" not in st.session_state:
        st.session_state.conversation_id = repository.get_or_create_active_conversation(user_id)
        st.session_state.conversation_owner = user_id
    if "voice_auto_start_v1" not in st.session_state:
        st.session_state.voice_auto_start_v1 = True
        st.session_state.voice_active = True
    if "voice_active" not in st.session_state:
        st.session_state.voice_active = True
    if "voice_processing" not in st.session_state:
        st.session_state.voice_processing = False
    if "pending_voice_request" not in st.session_state:
        st.session_state.pending_voice_request = None
    if "last_voice_event" not in st.session_state:
        st.session_state.last_voice_event = None
    if "speech_id" not in st.session_state:
        st.session_state.speech_id = 0
    if "greeting_id" not in st.session_state:
        st.session_state.greeting_id = 1
    if "speech_audio" not in st.session_state:
        st.session_state.speech_audio = ""
    if "last_model" not in st.session_state:
        st.session_state.last_model = ""
    if "confirm_delete_demo_order_id" not in st.session_state:
        st.session_state.confirm_delete_demo_order_id = ""
    if "demo_order_delete_notice" not in st.session_state:
        st.session_state.demo_order_delete_notice = ""
    if "store_query" not in st.session_state:
        st.session_state.store_query = ""
    if "store_category" not in st.session_state:
        st.session_state.store_category = "All"
    if "product_limit" not in st.session_state:
        st.session_state.product_limit = 12
