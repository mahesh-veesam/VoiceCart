"""Streamlit UI through the real graph with a synthetic signed-in shopper."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from voicecart.repositories.sqlite_repository import SQLiteRepository
from voicecart.services.firebase_auth_service import FirebaseAuthService
from voicecart.speech.tts import GoogleTextToSpeech


class StorefrontTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.database = Path(temp.name) / "ui.sqlite3"
        self.enterContext(patch.dict(os.environ, {
            "VOICECART_DATABASE_PATH": str(self.database), "VOICECART_MOCK_PAYMENT_RESULT": "approved",
            "VOICECART_MOCK_CAPTURE_RESULT": "approved", "VOICECART_MOCK_ORDER_RESULT": "created",
        }))
        self.enterContext(patch.object(FirebaseAuthService, "configured", True))
        self.enterContext(patch.object(GoogleTextToSpeech, "synthesize", return_value=b"demo"))
        self.ui = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=60)

    def run_ui(self):
        self.ui.run()
        self.assertFalse(self.ui.exception, [e.message for e in self.ui.exception])
        self.assertFalse(self.ui.error, [e.value for e in self.ui.error])

    def test_login_screen(self):
        self.run_ui()
        self.assertIn("Sign in to your account", [h.value for h in self.ui.subheader])
        self.assertFalse(self.ui.chat_input)

    def test_shopper_flow(self):
        self.ui.session_state["firebase_account"] = {
            "name": "Test Shopper", "uid": "ui-test", "role": "customer",
        }
        repo = SQLiteRepository(self.database)
        repo.save_preferences("ui-test", False, "Demo lane", "UPI")
        self.run_ui()
        picks = next(b for b in self.ui.button if b.label == "Picks for you")
        picks.click()
        self.run_ui()
        cid = self.ui.session_state["conversation_id"]
        self.assertIn("recommendations", repo.get_messages(cid, "ui-test")[-1]["content"])
        self.ui.chat_input[0].set_value("order the second one")
        self.run_ui()
        self.assertIn("order summary", repo.get_messages(cid, "ui-test")[-1]["content"])
        self.assertFalse(repo.list_orders("ui-test"))
        self.ui.chat_input[0].set_value("yes")
        self.run_ui()
        self.assertEqual(len(repo.list_orders("ui-test")), 1)
        self.assertIn("Reference ID", repo.get_messages(cid, "ui-test")[-1]["content"])

    def test_switch_and_speak_event(self):
        self.ui.session_state["firebase_account"] = {
            "name": "Demo", "uid": "voice-test", "role": "customer",
        }
        self.run_ui()
        event = {
            "eventId": 123, "action": "transcript",
            "text": "switch to Hindi and ₹800 तक चावल सुझाओ",
        }
        with patch("voicecart.ui.voice_control.voice_control", return_value=event):
            self.run_ui()
        cid = self.ui.session_state["conversation_id"]
        self.assertEqual(self.ui.session_state["voice_language"], "hi")
        messages = SQLiteRepository(self.database).get_messages(cid, "voice-test")
        self.assertEqual(len(messages), 2)
        self.assertIn("चावल", messages[-1]["content"])
        self.assertTrue(self.ui.session_state["speech_audio"])
