"""Opt-in integration tests. Use the configured model with synthetic, disposable orders."""

import json
from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dotenv import load_dotenv

from voicecart.config.settings import load_settings
from voicecart.repositories.sqlite_repository import SQLiteRepository
from voicecart.services.assistant_service import AssistantService
from voicecart.speech.tts import GoogleTextToSpeech


@unittest.skipUnless(os.environ.get("VOICECART_LIVE_TESTS") == "1", "opt in to model calls")
class LiveShopping(unittest.TestCase):
    def setUp(self):
        load_dotenv()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = SQLiteRepository(Path(temp.name) / "test.sqlite")
        self.app = AssistantService(self.repo, load_settings())
        self.user = "demo-shopper"
        self.cid = self.repo.get_or_create_active_conversation(self.user)
        self.repo.save_preferences(self.user, False, "Demo lane", "UPI")
        self.nodes = set()
        self.enterContext(patch.dict(os.environ, {
            "VOICECART_MOCK_PAYMENT_RESULT": "approved",
            "VOICECART_MOCK_ORDER_RESULT": "created",
            "VOICECART_MOCK_CAPTURE_RESULT": "approved",
        }))

    def ask(self, text, *, voice=False, language="en"):
        self.repo.save_message(self.cid, self.user, "user", text)
        with self.assertLogs("voicecart.agent.graph", "INFO") as logs:
            answer = self.app.handle(text, self.cid, self.user, language, "auto", "voice" if voice else "text")
        self.repo.save_message(self.cid, self.user, "assistant", answer)
        stages = [
            row.split("voicecart_stage=")[1].split()[0] for row in logs.output
            if "voicecart_stage=" in row and "duration_ms=" in row
        ]
        print(text, "=>", answer[:140], stages, flush=True)
        self.nodes.update(stages)
        self.assertTrue(answer.strip())
        self.assertFalse(any("failure=" in row for row in logs.output), logs.output)
        return answer

    def pending(self):
        value = self.repo.get_conversation(self.cid, self.user)["pending_action"]
        return json.loads(value) if value else {}

    def test_discovery(self):
        self.assertIn("Organic Brown Rice", self.ask("Show rice under 800 rupees"))
        comparison = self.ask("Compare Premium Basmati Rice and Organic Brown Rice")
        self.assertIn("Premium Basmati Rice", comparison)
        self.assertIn("Organic Brown Rice", comparison)
        self.assertIn("Rice", self.ask("Show me jasmine rice"))
        self.assertIn("replanning_agent", self.nodes)
        self.assertIn("recommendation_agent", self.nodes)
        self.assertTrue(self.app.llms.last_model)

    @unittest.skipUnless(os.environ.get("VOICECART_LOCAL_TESTS") == "1", "requires Ollama")
    def test_local_fallback(self):
        local = replace(load_settings(), gemini_api_key=None)
        self.app = AssistantService(self.repo, local)
        answer = self.ask("Show rice under 800")
        self.assertIn("Organic Brown Rice", answer)
        self.assertIn("₹800", answer)
        self.assertIn(self.app.llms.last_model, local.ollama_models.values())
        self.assertFalse(self.pending())

    def test_recovery_after_both_providers_fail(self):
        with patch.object(self.app.llms, "_model", side_effect=ConnectionError("synthetic outage")):
            with self.assertLogs("voicecart.agent.graph", "INFO") as logs:
                answer = self.app.handle("Show rice under 200", self.cid, self.user, "en")
        self.assertIn("Organic Brown Rice", answer)
        self.assertNotIn("Premium Basmati", answer)
        self.assertTrue(any("action=fallback" in line for line in logs.output))
        self.assertFalse(self.repo.list_orders(self.user))

    def test_spoken_replies(self):
        tts = GoogleTextToSpeech()
        for lang, prompt in [("hi", "चावल सुझाओ"), ("te", "బియ్యం సూచించండి"), ("en", "recommend rice")]:
            with self.subTest(language=lang):
                reply = self.ask(prompt, language=lang, voice=True)
                sound = tts.synthesize(reply.splitlines()[0], lang)
                self.assertGreater(len(sound), 500)

    def test_order_lifecycle(self):
        self.ask("Order two bags of rice")
        self.assertEqual(self.pending().get("type"), "selection")
        self.assertIn("quantity 2", self.ask("the second one", voice=True))
        self.assertEqual(self.pending().get("type"), "purchase")
        self.assertFalse(self.repo.list_orders(self.user))
        self.ask("yes", voice=True)
        order, = self.repo.list_orders(self.user)
        oid = order["order_id"]
        self.assertEqual(order["quantity"], 2)
        self.ask("I rate it 4 out of 5. Great service.")
        self.assertEqual(self.repo.list_feedback(self.user)[0]["rating"], 4)
        recent = self.ask("Show my recent calls", voice=True)
        self.assertIn(oid, recent)
        self.assertIn(f"₹{order['total_inr']:,}", recent)
        self.assertIn(oid, self.ask(f"Track my order {oid}"))
        self.repo.update_order_status(oid, "confirmed", "delivered")
        self.ask(f"Return my order {oid}")
        self.assertEqual(self.pending(), {"type": "return", "order_id": oid})
        self.assertIsNone(self.repo.get_return_for_order(oid, self.user))
        self.ask("हाँ", voice=True, language="hi")
        self.assertTrue(self.repo.get_return_for_order(oid, self.user))
        self.ask(f"Delete saved order {oid}")
        self.assertEqual(self.pending(), {"type": "delete", "order_id": oid})
        self.assertTrue(self.repo.get_order(oid, self.user))
        self.ask("అవును", voice=True, language="te")
        self.assertIsNone(self.repo.get_order(oid, self.user))
        self.assertIsNone(self.repo.get_return_for_order(oid, self.user))
        self.assertTrue({
            "transcript_correction_agent", "llm_supervisor", "planning_agent", "catalog_agent",
            "checkout_agent", "confirmation_agent", "order_tracking_agent", "returns_agent",
            "feedback_agent", "clarification_agent", "replanning_agent", "reflection_agent",
        }.issubset(self.nodes), self.nodes)
