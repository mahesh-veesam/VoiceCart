"""Render conversation history and handle typed and spoken input."""

import base64
import logging
import re
from time import perf_counter

import streamlit as st

from voicecart.domain.languages import (
    LANGUAGE_LABELS, remaining_request_after_language_command, voice_language_command,
)
from voicecart.domain.messages import message
from voicecart.services.assistant_service import AssistantService
from voicecart.speech.tts import GoogleTextToSpeech
from voicecart.ui import voice_control
from voicecart.ui.copy import ui_text


logger = logging.getLogger(__name__)
PRODUCT_IMAGE_PATTERN = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")


def encoded_speech(text: str, language: str) -> str:
    started = perf_counter()
    try:
        spoken_text = PRODUCT_IMAGE_PATTERN.sub("", text)
        spoken_text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", spoken_text)
        audio = GoogleTextToSpeech().synthesize(spoken_text, language)
    except Exception:
        logger.warning("voicecart_stage=tts status=failed language=%s", language)
        raise
    logger.info(
        "voicecart_stage=tts status=ok language=%s duration_ms=%d",
        language,
        round((perf_counter() - started) * 1000),
    )
    return "data:audio/mp3;base64," + base64.b64encode(audio).decode("ascii")


@st.cache_data(show_spinner=False, max_entries=3)
def greeting_speech(language: str) -> str:
    """Cache only common greetings. Shopper replies stay within a session."""
    return encoded_speech(message(language, "greeting"), language)


def render_chat_message(content: str) -> None:
    """Render saved product image markers as accessible Streamlit images."""
    images = PRODUCT_IMAGE_PATTERN.findall(content)
    visible_text = PRODUCT_IMAGE_PATTERN.sub("", content).strip()
    if visible_text:
        st.markdown(visible_text)
    if not images:
        return
    columns = st.columns(min(3, len(images)))
    for index, (alt_text, image_url) in enumerate(images):
        with columns[index % len(columns)]:
            try:
                st.image(image_url, alt=alt_text or "Product listing", width=180)
            except Exception:
                st.caption(f"Image unavailable: {alt_text or 'product listing'}")


def render_conversation_history(messages: list[dict], greeting: str) -> None:
    if not messages:
        messages = [{"role": "assistant", "content": greeting}]
    with st.expander(
        "Conversation with VoiceCart",
        expanded=bool(st.session_state.voice_active or st.session_state.speech_audio),
    ):
        for message in messages[-8:]:
            with st.chat_message(message["role"]):
                render_chat_message(message["content"])


def read_request(
    user_id: str, language: str, suggestion_request: str | None, speech_speed: float, greeting_audio: str,
) -> tuple[str | None, str]:
    with st.container(key="voicecart-floating-assistant"):
        st.markdown(f"### {ui_text(language, 'talk')}")
        st.caption(ui_text(language, "voice_languages"))
        if st.session_state.voice_active:
            listening_text = "వింటున్నాను… మాట్లాడండి. మీరు ఆపిన తర్వాత వినడం ముగుస్తుంది." if language == "te" else ui_text(language, "listening")
            ready_text = "తదుపరి అభ్యర్థన కోసం సిద్ధంగా ఉంది." if language == "te" else ui_text(language, "ready")
            speaking_text = "సమాధానం చెబుతోంది…" if language == "te" else ui_text(language, "speaking")
            greeting_text = "స్వాగత సందేశం చెబుతోంది…" if language == "te" else ui_text(language, "greeting")
            processing_text = "మీ అభ్యర్థనను ప్రాసెస్ చేస్తున్నాను…" if language == "te" else ui_text(language, "processing")
        else:
            listening_text = "వింటున్నాను…" if language == "te" else ui_text(language, "listening")
            ready_text = "వాయిస్ ఆపివేయబడింది. కొనసాగించడానికి మళ్లీ వినడాన్ని ప్రారంభించండి." if language == "te" else ui_text(language, "paused")
            speaking_text = "సమాధానం చెబుతోంది…" if language == "te" else ui_text(language, "speaking")
            greeting_text = "స్వాగత సందేశం చెబుతోంది…" if language == "te" else ui_text(language, "greeting")
            processing_text = "మీ అభ్యర్థనను ప్రాసెస్ చేస్తోంది…" if language == "te" else ui_text(language, "processing")
        pause_label = "వినడం ఆపండి" if language == "te" else ui_text(language, "pause")
        resume_label = "మళ్లీ వినడం ప్రారంభించండి" if language == "te" else ui_text(language, "resume")
        voice_event = voice_control.voice_control(
            language=language,
            active=st.session_state.voice_active,
            autoStart=True,
            processing=st.session_state.voice_processing,
            processingText=processing_text,
            greetingText=greeting_text,
            listeningText=listening_text,
            readyText=ready_text,
            speakingText=speaking_text,
            greetingAudio=greeting_audio,
            greetingId=st.session_state.greeting_id,
            speechAudio=st.session_state.speech_audio,
            speechId=st.session_state.speech_id,
            speechSpeed=speech_speed,
            pauseLabel=pause_label,
            resumeLabel=resume_label,
            key=f"voicecart-microphone-{user_id}",
        )

    request_text = st.chat_input(ui_text(language, "chat"), key="voicecart-chat-input")
    request_source = "text"
    if suggestion_request:
        request_text = suggestion_request
    if voice_event and voice_event.get("eventId") != st.session_state.last_voice_event:
        st.session_state.last_voice_event = voice_event.get("eventId")
        action = voice_event.get("action")
        if action == "start":
            st.session_state.voice_active = True
            st.session_state.greeting_id += 1
            st.rerun()
        if action == "pause":
            st.session_state.voice_active = False
            st.rerun()
        if action == "end":
            st.session_state.voice_active = False
            st.session_state.speech_audio = ""
            st.rerun()
        if action == "transcript":
            logger.info(
                "voicecart_stage=speech_recognition recognition_ms=%s first_result_ms=%s",
                voice_event.get("recognitionDurationMs", "unknown"),
                voice_event.get("firstResultMs", "unknown"),
            )
            transcript = voice_event.get("text", "").strip()
            if transcript:
                requested_language = voice_language_command(transcript)
                if requested_language:
                    requested_label = LANGUAGE_LABELS[requested_language]
                    current_label = LANGUAGE_LABELS[language]
                    remaining_request = remaining_request_after_language_command(transcript)
                    if requested_label != current_label:
                        st.session_state.voice_language_choice_pending = requested_language
                        st.session_state.voice_language_change_notice = {
                            "en": "Voice language switched to English.",
                            "te": "భాష తెలుగులోకి మార్చబడింది.",
                            "hi": "भाषा हिन्दी में बदल दी गई है।",
                        }[requested_language]
                    else:
                        st.session_state.voice_language_change_notice = {
                            "en": "Voice language is already English.",
                            "te": "వాయిస్ భాష ఇప్పటికే తెలుగు.",
                            "hi": "वॉइस भाषा पहले से हिन्दी है।",
                        }[requested_language]
                    st.session_state.pending_voice_request = remaining_request or None
                    st.session_state.voice_processing = bool(remaining_request)
                    st.session_state.speech_audio = ""
                    st.session_state.speech_id += 1
                    st.rerun()
                st.session_state.pending_voice_request = transcript
                st.session_state.voice_processing = True
                st.rerun()

    if not request_text:
        request_text = st.session_state.pending_voice_request
        st.session_state.pending_voice_request = None
        if request_text:
            request_source = "voice"
    return request_text, request_source


def render_conversation(
    assistant: AssistantService, user_id: str, language: str, suggestion: str | None,
    speech_speed: float, delivery_updates: bool, speech_enabled: bool,
) -> None:
    greeting = message(language, "greeting")
    if error_notice := st.session_state.pop("chat_error", None):
        st.warning(error_notice)
    messages = assistant.repository.get_messages(st.session_state.conversation_id, user_id, limit=8)
    render_conversation_history(messages, greeting)
    try:
        greeting_audio = greeting_speech(language) if speech_enabled else ""
    except Exception:
        greeting_audio = ""
    request_text, request_source = read_request(user_id, language, suggestion, speech_speed, greeting_audio)
    if request_text:
        st.session_state.speech_audio = ""
        assistant_started = perf_counter()
        try:
            reply = assistant.chat(
                request_text,
                st.session_state.conversation_id,
                user_id,
                language,
                "auto",
                request_source,
            )
            st.session_state.last_model = assistant.llms.last_model or "local/cloud model"
        except Exception as error:
            logger.warning("voicecart_stage=assistant_turn error_type=%s", type(error).__name__)
            st.session_state.chat_error = (
                "The shopping assistant is temporarily unavailable. Check the app connection and try again."
                if language == "en"
                else "షాపింగ్ సహాయకుడు ప్రస్తుతం అందుబాటులో లేరు. యాప్ కనెక్షన్‌ను తనిఖీ చేసి మళ్లీ ప్రయత్నించండి."
                if language == "te"
                else "खरीदारी सहायक अभी उपलब्ध नहीं है। ऐप का कनेक्शन जाँचकर फिर कोशिश करें।"
            )
            st.session_state.voice_processing = False
            st.rerun()
        logger.info(
            "voicecart_stage=assistant_turn duration_ms=%d",
            round((perf_counter() - assistant_started) * 1000),
        )
        st.session_state.voice_processing = False
        st.session_state.speech_id += 1
        try:
            st.session_state.speech_audio = encoded_speech(reply, language) if speech_enabled else ""
        except Exception:
            st.session_state.speech_audio = ""
            st.session_state.tts_failed = True
        st.rerun()

    if st.session_state.pop("tts_failed", False):
        st.info("Spoken audio is unavailable. Your reply is available as text.")
    if st.session_state.speech_audio:
        audio_data = base64.b64decode(st.session_state.speech_audio.split(",", 1)[1])
        st.audio(audio_data, format="audio/mp3")

    st.caption("Voice listening starts automatically. Allow microphone access when your browser asks; you can always type instead.")
    if delivery_updates:
        st.caption("Order updates appear in this app only. No external messages are sent.")
    st.caption("Checkout preview: this app does not place orders with retailers or process payments.")
