from typing import Optional


RESPONSES = {
    "greeting": "Hello! I can help with orders, refunds, payments, passwords, products, or delivery. What can I do for you?",
    "order_tracking": "I can help with order tracking. Please share your order number (not payment or card details), or ask for an agent if you need an account-specific update.",
    "order_cancellation": "I can help with a cancellation request. Please share your order number. If it has already shipped, our support team can check the available options.",
    "refund_request": "I’m sorry there’s an issue. Please share your order number and a brief reason for the refund. An agent can review account-specific refund eligibility.",
    "payment_issues": "I’m sorry about the payment issue. Please don’t send card numbers, security codes, or passwords here. Tell me what happened, or I can connect you with support.",
    "password_reset": "Use the “Forgot password” option on your account sign-in page to request a secure reset link. If you still can’t access your account, ask me for a human agent.",
    "product_information": "I can help find product information. Tell me the product name or what features you’re looking for.",
    "delivery_information": "Delivery options and timing depend on the destination and item. Share the destination region and product, or ask for an agent to check a specific order.",
    "human_agent": "I’ll forward this conversation to our support team now.",
    "unknown_query": "I’m not certain I understood that. Could you rephrase it? You can also ask for a human agent and I’ll forward the conversation.",
}


def generate_response(intent: str, faq_answer: Optional[str] = None) -> str:
    """Prefer the configured database FAQ answer, with a safe built-in fallback."""
    return faq_answer or RESPONSES.get(intent, RESPONSES["unknown_query"])
