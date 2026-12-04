import re
from typing import Dict, Tuple


# Phrase-based rules keep this lightweight and easy to extend without external APIs.
INTENT_PHRASES: Dict[str, Tuple[str, ...]] = {
    "greeting": ("hello", "hi", "hey", "good morning", "good afternoon", "good evening"),
    "order_tracking": (
        "track my order", "where is my order", "order status", "tracking number",
        "track order", "order tracking", "where is my package", "where is my parcel",
        "track my package", "shipment status", "where is my shipment", "delivery status",
    ),
    "order_cancellation": (
        "cancel my order", "cancel order", "stop my order", "order cancellation",
        "cancel", "cancellation",
    ),
    "refund_request": ("refund", "money back", "return my order", "request a return"),
    "payment_issues": (
        "payment failed", "payment issue", "charged twice", "double charged",
        "billing problem", "payment problem", "card was declined",
    ),
    "password_reset": (
        "reset my password", "forgot password", "forgot my password", "can't log in",
        "cannot log in", "password reset", "change my password",
    ),
    "product_information": (
        "product details", "tell me about", "product information", "is this available",
        "product features", "product question",
    ),
    "delivery_information": (
        "delivery time", "shipping time", "delivery options", "shipping options",
        "shipping policy", "delivery information",
    ),
    "human_agent": (
        "human agent", "talk to a person", "speak to someone", "live agent",
        "customer service representative", "real person", "talk to an agent",
        "talk to a human", "speak to a human", "human support", "connect me to an agent",
        "agent",
    ),
}

_WORD_PATTERN = re.compile(r"[a-z0-9']+")


def detect_intent(message: str) -> dict:
    """Return the best rule match and a normalized confidence score."""
    normalized = " ".join(_WORD_PATTERN.findall(message.lower()))
    if not normalized:
        return {"intent": "unknown_query", "confidence": 0.0}

    scores = {}
    for intent, phrases in INTENT_PHRASES.items():
        matched = [
            phrase for phrase in phrases
            if re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", normalized)
        ]
        if matched:
            scores[intent] = max(len(phrase.split()) for phrase in matched)

    if not scores:
        return {"intent": "unknown_query", "confidence": 0.0}

    best_intent = max(scores, key=scores.get)
    if sum(score == scores[best_intent] for score in scores.values()) > 1:
        return {"intent": "unknown_query", "confidence": 0.0}

    confidence = min(0.99, 0.55 + (scores[best_intent] * 0.12))
    if confidence < 0.65:
        return {"intent": "unknown_query", "confidence": confidence}
    return {"intent": best_intent, "confidence": confidence}
