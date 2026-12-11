"""Small server-only adapter for Razorpay Orders, payments, and HMAC signatures."""

import hashlib
import hmac
import logging

import requests
from django.conf import settings


logger = logging.getLogger(__name__)


class GatewayConfigurationError(Exception):
    """Razorpay credentials or webhook configuration are incomplete."""


class GatewayUnavailableError(Exception):
    """The gateway could not complete a server-side operation."""


def is_gateway_configured():
    return bool(
        settings.RAZORPAY_KEY_ID
        and settings.RAZORPAY_KEY_SECRET
        and settings.RAZORPAY_WEBHOOK_SECRET
    )


def _credentials():
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise GatewayConfigurationError(
            "Razorpay sandbox or production API keys are not configured."
        )
    return settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET


def _request(method, endpoint, **kwargs):
    key_id, key_secret = _credentials()
    url = f"{settings.RAZORPAY_API_BASE_URL.rstrip('/')}/{endpoint.lstrip('/')}"
    try:
        response = requests.request(
            method,
            url,
            auth=(key_id, key_secret),
            timeout=(5, 20),
            **kwargs,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.exception("Razorpay request failed for endpoint %s", endpoint)
        raise GatewayUnavailableError(
            "The payment gateway is temporarily unavailable. No payment was confirmed."
        ) from exc


def create_order(payment):
    if payment.currency != "INR":
        raise GatewayConfigurationError("Razorpay checkout is configured for INR only.")
    amount_paise = int(payment.amount * 100)
    if amount_paise < 1:
        raise GatewayConfigurationError("A Razorpay order must have a positive amount.")
    return _request(
        "POST",
        "/orders",
        json={
            "amount": amount_paise,
            "currency": payment.currency,
            "receipt": payment.pk.hex,
            "notes": {
                "payment_id": str(payment.pk),
                "studio_id": str(payment.studio_id),
            },
            "partial_payment": False,
        },
    )


def fetch_payment(payment_id):
    return _request("GET", f"/payments/{payment_id}")


def verify_checkout_signature(order_id, payment_id, signature):
    _, key_secret = _credentials()
    message = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(
        key_secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, str(signature or ""))


def verify_webhook_signature(raw_body, signature):
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise GatewayConfigurationError(
            "RAZORPAY_WEBHOOK_SECRET is not configured."
        )
    expected = hmac.new(
        settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, str(signature or ""))
