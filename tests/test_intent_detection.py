import unittest

from intent_detection import detect_intent


class IntentDetectionTests(unittest.TestCase):
    def test_detects_required_customer_intents(self):
        examples = {
            "Hi there!": "greeting",
            "Can you check my order tracking?": "order_tracking",
            "I need to cancel my order": "order_cancellation",
            "I would like a refund": "refund_request",
            "My payment failed": "payment_issues",
            "I forgot my password": "password_reset",
            "Tell me about this product": "product_information",
            "What are your delivery options?": "delivery_information",
            "Please connect me to an agent": "human_agent",
        }
        for message, expected in examples.items():
            with self.subTest(message=message):
                result = detect_intent(message)
                self.assertEqual(result["intent"], expected)
                self.assertGreaterEqual(result["confidence"], 0.65)

    def test_unknown_and_ambiguous_messages_stay_unknown(self):
        for message in ("", "asdkj 4837 ???", "cancel and refund"):
            with self.subTest(message=message):
                self.assertEqual(detect_intent(message)["intent"], "unknown_query")

    def test_intent_matching_uses_word_boundaries(self):
        self.assertEqual(detect_intent("This is a highlight").get("intent"), "unknown_query")


if __name__ == "__main__":
    unittest.main()
