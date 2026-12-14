from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from kintsugi_tax_platform_sdk import models

from checkout import build_checkout_session_params
from main import build_payment_intent_params, resolve_payment_request
from money import from_minor_units, to_minor_units
from schemas import CreatePaymentIntentRequest, ResolvedPaymentRequest
from transaction_sync import sync_transaction_from_payment_intent


@pytest.mark.anyio
@pytest.mark.parametrize("expanded", [True, False])
@pytest.mark.parametrize(
    ("currency", "subtotal", "tax"),
    [("jPy", 5000, 300), ("kWd", 5, 0.3)],
)
async def test_charge_and_sync(
    payment_request: ResolvedPaymentRequest,
    estimate: models.TransactionEstimateResponse,
    expanded: bool,
    currency: str,
    subtotal: float,
    tax: float,
) -> None:
    payment_request.currency = currency
    payment_request.line_items[0].amount = subtotal
    estimate = estimate.model_copy(
        update={
            "currency": currency.upper(),
            "total_tax_amount_calculated": str(tax),
            "taxable_amount": str(subtotal),
        }
    )
    estimate.transaction_items[0] = estimate.transaction_items[0].model_copy(
        update={
            "amount": str(subtotal),
            "tax_amount": str(tax),
            "taxable_amount": str(subtotal),
        }
    )
    intent, totals = build_payment_intent_params(payment_request, "est_1", estimate)
    checkout, _ = build_checkout_session_params(
        payment_request,
        "est_1",
        estimate,
        success_url="https://shop.test/ok",
        cancel_url="https://shop.test/cancel",
    )
    assert intent["currency"] == currency.lower()
    assert totals.subtotal_cents == 5000
    assert totals.tax_cents == 300
    assert intent["amount"] == 5300 + totals.fee_cents
    assert intent["metadata"]["total_amount"] == "5300"
    items = checkout["line_items"]
    assert items[0]["price_data"]["unit_amount"] == 5000
    assert (
        sum(i["price_data"]["unit_amount"] * i["quantity"] for i in items)
        == intent["amount"]
    )

    sdk = MagicMock()
    sdk.transactions.create_async = AsyncMock(return_value=SimpleNamespace(id="tr_1"))
    pi = SimpleNamespace(
        id="pi_1",
        created=1700000000,
        currency=currency.lower(),
        metadata=intent["metadata"],
        amount_details=intent["amount_details"] if expanded else None,
    )
    await sync_transaction_from_payment_intent(sdk, pi)
    call = sdk.transactions.create_async.await_args
    assert call is not None
    sale = call.kwargs
    assert sale["currency"] == models.CurrencyEnum(currency.upper())
    assert sale["total_amount"] == subtotal + tax
    assert sale["total_tax_amount_calculated"] == tax
    assert sale["transaction_items"][0]["amount"] == subtotal
    assert sale["transaction_items"][0]["tax_amount_calculated"] == tax


@pytest.mark.anyio
async def test_default_price_uses_matching_currency(
    monkeypatch: pytest.MonkeyPatch, payment_request: ResolvedPaymentRequest
) -> None:
    stripe = MagicMock()
    stripe.v1.products.retrieve_async = AsyncMock(
        return_value=SimpleNamespace(id="prod_1", name="Plan", default_price="price_1")
    )
    stripe.v1.prices.retrieve_async = AsyncMock(
        return_value=SimpleNamespace(currency="jpy", unit_amount=5000)
    )
    monkeypatch.setattr("main.client", stripe)
    request = CreatePaymentIntentRequest(
        currency="JPY",
        customer=payment_request.customer,
        shipping_address=payment_request.shipping_address,
    )
    resolved = await resolve_payment_request(request)
    assert resolved.line_items[0].amount == 5000
    request.currency = "usd"
    with pytest.raises(HTTPException) as exc:
        await resolve_payment_request(request)
    assert exc.value.status_code == 422


@pytest.mark.parametrize(
    ("code", "minor"),
    [
        ("JPY", 5),
        ("krw", 5),
        ("usd", 500),
        ("ISK", 500),
        ("UGX", 500),
        ("HUF", 500),
        ("TWD", 500),
        ("BHD", 5000),
        ("JOD", 5000),
        ("kwd", 5000),
        ("OMR", 5000),
        ("TND", 5000),
    ],
)
def test_stripe_charge_precision(code: str, minor: int) -> None:
    assert to_minor_units(5, code) == minor
    assert from_minor_units(minor, code) == 5


def test_three_decimal_rounds_to_multiples_of_ten() -> None:
    assert to_minor_units(5.124, "KWD") == 5120
    assert to_minor_units(5.125, "KWD") == 5130
    assert from_minor_units(5120, "KWD") == 5.12


def test_three_decimal_fee_and_unit_price_stay_multiples_of_ten(
    payment_request: ResolvedPaymentRequest,
    estimate: models.TransactionEstimateResponse,
) -> None:
    payment_request.currency = "kwd"
    payment_request.line_items[0].amount = 5.01
    payment_request.line_items[0].quantity = 2
    estimate = estimate.model_copy(
        update={
            "currency": "KWD",
            "total_tax_amount_calculated": "0.305",
            "taxable_amount": "5.010",
        }
    )
    estimate.transaction_items[0] = estimate.transaction_items[0].model_copy(
        update={"amount": "5.010", "tax_amount": "0.305", "taxable_amount": "5.010"}
    )
    intent, totals = build_payment_intent_params(payment_request, "est_1", estimate)
    checkout, _ = build_checkout_session_params(
        payment_request,
        "est_1",
        estimate,
        success_url="https://shop.test/ok",
        cancel_url="https://shop.test/cancel",
    )
    assert totals.subtotal_cents == 5010
    assert totals.tax_cents == 310
    assert totals.fee_cents % 10 == 0
    assert intent["amount"] % 10 == 0
    product = checkout["line_items"][0]
    assert product["quantity"] == 1
    assert product["price_data"]["unit_amount"] == 5010
    assert all(i["price_data"]["unit_amount"] % 10 == 0 for i in checkout["line_items"])


@pytest.mark.parametrize("quantity", [0.5, 1.5, 3])
def test_checkout_keeps_the_line_subtotal_when_unit_price_is_inexact(
    payment_request: ResolvedPaymentRequest,
    estimate: models.TransactionEstimateResponse,
    quantity: float,
) -> None:
    payment_request.line_items[0].amount = 50
    payment_request.line_items[0].quantity = quantity
    checkout, totals = build_checkout_session_params(
        payment_request,
        "est_1",
        estimate,
        success_url="https://shop.test/ok",
        cancel_url="https://shop.test/cancel",
    )
    product = checkout["line_items"][0]
    assert (
        product["price_data"]["unit_amount"] * product["quantity"]
        == totals.subtotal_cents
        == 5000
    )
