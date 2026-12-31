"""Run full agent turns against disposable SQLite and the bundled catalog, without network I/O."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from voicecart.config.settings import Settings
from voicecart.repositories.sqlite_repository import SQLiteRepository
from voicecart.schemas.intent import IntentSchema
from voicecart.services.assistant_service import AssistantService
from voicecart.services.commerce_service import InsufficientStockError
from voicecart.services.llm_service import LLMUnavailableError


class AgentFlows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = SQLiteRepository(Path(temp.name) / "shopping.sqlite")
        self.service = AssistantService(self.repo, Settings())
        self.llm = self.enterContext(patch.object(
            self.service.llms, "invoke_structured", side_effect=LLMUnavailableError("model offline")
        ))
        self.enterContext(patch.dict(os.environ, {
            "VOICECART_MOCK_PAYMENT_RESULT": "approved", "VOICECART_MOCK_ORDER_RESULT": "created",
            "VOICECART_MOCK_CAPTURE_RESULT": "approved",
        }))
        self.repo.save_preferences("a", False, "Demo lane", "UPI")

    def ask(self, text, language="en", user="a", source="text"):
        cid = self.repo.get_or_create_active_conversation(user)
        self.repo.save_message(cid, user, "user", text)
        answer = self.service.handle(text, cid, user, language, request_source=source)
        self.assertTrue(answer.strip())
        self.repo.save_message(cid, user, "assistant", answer)
        return answer

    def pending(self, user="a"):
        cid = self.repo.get_or_create_active_conversation(user)
        payload = self.repo.get_conversation(cid, user)["pending_action"]
        return json.loads(payload) if payload else {}

    def quote(self):
        self.ask("Recommend rice under 800")
        self.ask("order the second one")
        pending = self.pending()
        self.assertEqual(pending["type"], "purchase")
        return self.repo.get_quote(pending["quote_id"], "a")

    def model_plan(self, name, plan, tool, **kwargs):
        self.llm.side_effect = None
        self.llm.return_value = IntentSchema(
            intent=name, agent_plan=plan, first_action={"tool_name": tool, **kwargs}, **kwargs
        )

    def test_offline_search_and_suggestions(self):
        with self.assertLogs("voicecart.agent.graph", "INFO") as logs:
            text = self.ask("Show rice under ₹200")
        self.assertTrue(any("action=fallback" in line for line in logs.output))
        self.assertIn("Organic Brown Rice", text)
        self.assertNotIn("Premium Basmati", text)
        self.assertNotIn("Tell the user", text)
        self.assertIn("alternatives", self.ask("Show jasmine rice"))
        self.assertFalse(self.repo.list_orders("a"))
        self.assertIn("couldn't understand", self.ask("buy a laptop"))

    def test_transient_reads_are_retried_once(self):
        catalog = self.service.catalog
        products = catalog.list_products()
        with patch.object(catalog, "list_products", side_effect=[TimeoutError(), products]) as read:
            self.assertIn("recommendations", self.ask("Recommend products for me"))
            self.assertEqual(read.call_count, 2)
        with patch.object(catalog, "search", side_effect=ConnectionError()) as read:
            self.assertIn("couldn't load", self.ask("show rice"))
            self.assertEqual(read.call_count, 2)

    def test_read_failure_is_safe_and_localized(self):
        with patch.object(self.service.catalog, "search", side_effect=ValueError("private details")) as read:
            reply = self.ask("चावल दिखाओ", "hi")
            self.assertIn("उपलब्ध नहीं", reply)
            self.assertNotIn("private", reply)
            self.assertEqual(read.call_count, 1)

    def test_hindi_and_telugu_voice_choices(self):
        for lang, query, rice, order, cancel in [
            ("hi", "₹800 तक चावल सुझाओ", "चावल", "दूसरा वाला ऑर्डर करो", "जी नहीं"),
            ("te", "₹800 లోపు బియ్యం సూచించండి", "బియ్యం", "రెండోది ఆర్డర్ చేయండి", "కాదు"),
        ]:
            with self.subTest(language=lang):
                self.assertIn(rice, self.ask(query, lang, source="voice"))
                choice = self.pending()["product_ids"][1]
                self.ask(order, lang, source="voice")
                quote_id = self.pending()["quote_id"]
                self.assertEqual(self.repo.get_quote(quote_id, "a")["product_id"], choice)
                self.ask(cancel, lang, source="voice")
                self.assertEqual(self.repo.get_quote(quote_id, "a")["status"], "released")
                self.assertFalse(self.repo.list_orders("a"))
        self.llm.assert_not_called()

    def test_total_budget_weight_and_quantity(self):
        text = self.ask("recommend 2 bags of rice under 300")
        self.assertIn("× 2 = ₹224", text)
        self.assertNotIn("Basmati", text)
        self.assertIn("total ₹224", self.ask("order the first one"))
        self.ask("cancel")
        self.assertIn("× 2 = ₹224", self.ask("recommend 2 kg rice under 250"))
        self.assertIn("quantity 2", self.ask("order the first one"))
        self.assertEqual(self.pending()["type"], "purchase")
        self.assertIn("still pending", self.ask("show rice"))
        self.assertEqual(self.pending()["type"], "purchase")
        self.ask("no")
        self.assertFalse(self.pending())
        self.assertFalse(self.repo.inventory_in_use())

    def test_new_request_releases_unfinished_quote(self):
        quote = self.quote()
        self.model_plan("search", ["catalog_agent"], "search_products", query="rice")
        self.ask("show rice")
        self.assertFalse(self.pending())
        self.assertEqual(self.repo.get_quote(quote["quote_id"], "a")["status"], "released")

    def test_explicit_choice_required(self):
        self.model_plan("purchase", ["checkout_agent"], "prepare_order_quote", query="rice", quantity=2)
        self.assertIn("Which product", self.ask("order two bags of rice"))
        products = self.pending()["product_ids"]
        self.assertIn("Which product", self.ask("yes"))
        self.assertIn("Which product", self.ask("option 8"))
        self.assertEqual(self.pending()["product_ids"], products)
        self.assertFalse(self.repo.inventory_in_use())
        self.assertIn("quantity 2", self.ask("the second one"))
        self.assertEqual(self.repo.inventory_in_use(), {products[1]: 2})

    def test_no_consent_from_model_or_wrong_account(self):
        quote = self.quote()
        self.model_plan("confirm", ["confirmation_agent"], "confirm_purchase")
        self.assertIn("Please answer", self.ask("yes but change the address", source="voice"))
        self.assertEqual(self.pending()["quote_id"], quote["quote_id"])
        self.ask("yes", user="b")
        self.assertFalse(self.repo.list_orders("b"))
        self.assertFalse(self.repo.list_orders("a"))
        self.ask("yes")
        self.ask("yes")
        self.assertEqual(len(self.repo.list_orders("a")), 1)
        self.assertEqual(self.repo.get_quote(quote["quote_id"], "a")["status"], "committed")

    def test_payment_failure_paths(self):
        for variable, value, status in [
            ("VOICECART_MOCK_PAYMENT_RESULT", "declined", "released"),
            ("VOICECART_MOCK_ORDER_RESULT", "failed", "released"),
            ("VOICECART_MOCK_CAPTURE_RESULT", "failed", "recovery_required"),
        ]:
            with self.subTest(variable=variable), patch.dict(os.environ, {variable: value}):
                quote = self.quote()
                self.assertIn("could not be completed", self.ask("yes"))
                self.assertEqual(self.repo.get_quote(quote["quote_id"], "a")["status"], status)
                self.assertEqual(self.repo.count_confirmed_orders(), 0)
                self.assertFalse(self.pending())

    def test_uncertain_write_is_not_replayed(self):
        self.quote()
        with patch.object(self.service.payments, "authorize", side_effect=TimeoutError()) as authorize:
            self.assertIn("didn't repeat", self.ask("yes"))
            self.ask("yes")
            self.assertEqual(authorize.call_count, 1)
        self.assertFalse(self.repo.list_orders("a"))

    def test_recommendations_respect_user_feedback_and_history(self):
        self.quote()
        self.ask("yes")
        self.assertIn("Rice", self.ask("Recommend products for me").splitlines()[1])
        self.repo.save_feedback("a", 1, "avoid basmati")
        self.assertNotIn("Basmati", self.ask("Recommend rice"))
        self.assertIn("Basmati", self.ask("Recommend rice", user="b"))

    def test_replan_on_unavailable_and_over_budget(self):
        self.model_plan("purchase", ["checkout_agent"], "prepare_order_quote", query="Premium Basmati Rice")
        self.assertIn("alternatives", self.ask("buy premium basmati rice under ₹300"))
        self.assertNotIn("1", self.pending()["product_ids"])
        self.assertFalse(self.repo.inventory_in_use())
        with patch.object(self.service.commerce, "create_quote", side_effect=InsufficientStockError()) as reserve:
            answer = self.ask("buy premium basmati rice")
            self.assertIn("stock", answer)
            self.assertEqual(reserve.call_count, 1)
            self.assertFalse(self.repo.inventory_in_use())

    def test_concurrent_confirmations_and_last_unit(self):
        product = replace(self.service.catalog.get("1"), stock=1)

        def reserve(user):
            try:
                return self.service.commerce.create_quote(user, "1", 1, "Demo lane", "UPI")
            except InsufficientStockError:
                return None

        with ThreadPoolExecutor(2) as pool:
            with patch.object(self.service.catalog, "get", return_value=product):
                quotes = list(pool.map(reserve, ("a", "b")))
            self.assertEqual(sum(bool(q) for q in quotes), 1)
            self.quote()
            confirmations = list(pool.map(self.ask, ("yes", "yes")))
            self.assertEqual(sum("Reference ID" in msg for msg in confirmations), 1)
            self.assertEqual(len(self.repo.list_orders("a")), 1)
