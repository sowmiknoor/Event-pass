"""SSLCommerz payment gateway: start a payment session and validate the result.
Docs: https://developer.sslcommerz.com/doc/v4/"""
from decimal import Decimal

import httpx

from app.core.config import settings


class SSLCommerzNotConfigured(RuntimeError):
    pass


def _base_url() -> str:
    return "https://sandbox.sslcommerz.com" if settings.sslcommerz_sandbox else "https://securepay.sslcommerz.com"


def _require_config() -> None:
    if not (settings.sslcommerz_store_id and settings.sslcommerz_store_password):
        raise SSLCommerzNotConfigured("Set SSLCOMMERZ_STORE_ID and SSLCOMMERZ_STORE_PASSWORD in backend/.env")


def init_payment(*, tran_id: str, amount: Decimal, currency: str, customer_name: str,
                 customer_email: str, customer_phone: str, product_name: str,
                 success_url: str, fail_url: str, cancel_url: str, ipn_url: str | None = None) -> dict:
    """Returns the gateway response; redirect the user to `GatewayPageURL`."""
    _require_config()
    data = {
        "store_id": settings.sslcommerz_store_id,
        "store_passwd": settings.sslcommerz_store_password,
        "total_amount": str(amount),
        "currency": currency,
        "tran_id": tran_id,
        "success_url": success_url,
        "fail_url": fail_url,
        "cancel_url": cancel_url,
        "cus_name": customer_name,
        "cus_email": customer_email,
        "cus_phone": customer_phone,
        "cus_add1": "N/A",
        "cus_city": "Dhaka",
        "cus_country": "Bangladesh",
        "shipping_method": "NO",
        "product_name": product_name,
        "product_category": "Event Ticket",
        "product_profile": "non-physical-goods",
    }
    if ipn_url:
        data["ipn_url"] = ipn_url
    resp = httpx.post(f"{_base_url()}/gwprocess/v4/api.php", data=data, timeout=30)
    resp.raise_for_status()
    return resp.json()


def validate_payment(val_id: str) -> dict:
    """Server-side verification; trust the payment only if status is VALID or VALIDATED
    and amount / currency / tran_id match the booking."""
    _require_config()
    resp = httpx.get(
        f"{_base_url()}/validator/api/validationserverAPI.php",
        params={"val_id": val_id, "store_id": settings.sslcommerz_store_id,
                "store_passwd": settings.sslcommerz_store_password, "format": "json"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()
