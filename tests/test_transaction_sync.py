import json
from datetime import UTC, datetime
from types import SimpleNamespace

from kintsugi_tax_platform_sdk import models

from main import build_payment_intent_params
from schemas import Address, CustomerInfo, ResolvedPaymentRequest
from tax import ESTIMATE_ITEMS_METADATA_KEY, compact_estimate_item
from transaction_sync import (
    build_addresses,
    build_transaction_items_from_metadata,
    stripe_metadata_dict,
)


def test_untaxed_estimate_line_records_zero_tax_without_imported_tax() -> None:
    # A null tax from the API makes the compactor leave out the "t" key.
    untaxed_line = models.TransactionItemEstimateResponse.model_construct(
        external_product_id="gift-card",
        quantity="1",
        amount="20.00",
        tax_amount=None,
        tax_rate=None,
        taxable_amount=None,
        product_name=None,
    )
    compact = compact_estimate_item(untaxed_line)
    assert "t" not in compact
    metadata = {ESTIMATE_ITEMS_METADATA_KEY: json.dumps([compact])}

    items = build_transaction_items_from_metadata(
        SimpleNamespace(id="pi_1"),
        metadata,
        datetime(2026, 1, 1, tzinfo=UTC),
    )

    assert len(items) == 1
    assert items[0]["amount"] == 20.0
    assert items[0]["tax_amount_calculated"] == 0.0
    assert "tax_amount_imported" not in items[0]


def _build(metadata: dict[str, str]) -> list[dict]:
    return build_transaction_items_from_metadata(
        SimpleNamespace(id="pi_1"),
        metadata,
        datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_explicit_zero_tax_line_keeps_imported_tax_of_zero() -> None:
    compact = {"p": "book", "q": 1.0, "a": 20.0, "t": 0.0}

    items = _build({ESTIMATE_ITEMS_METADATA_KEY: json.dumps([compact])})

    assert items[0]["tax_amount_calculated"] == 0.0
    assert items[0]["tax_amount_imported"] == 0.0


def test_mixed_taxed_and_untaxed_lines_each_record_their_own_tax() -> None:
    compact_items = [
        {"p": "widget", "q": 1.0, "a": 75.0, "t": 4.5},
        {"p": "gift-card", "q": 1.0, "a": 20.0},
    ]

    items = _build({ESTIMATE_ITEMS_METADATA_KEY: json.dumps(compact_items)})

    assert [item["tax_amount_calculated"] for item in items] == [4.5, 0.0]
    assert sum(item["tax_amount_calculated"] for item in items) == 4.5
    assert "tax_amount_imported" not in items[1]


def test_legacy_snapshot_with_null_line_tax_records_zero_tax() -> None:
    legacy = {
        "transaction_items": [
            {"external_product_id": "gift-card", "amount": "20.00", "tax_amount": None}
        ]
    }

    items = _build({"estimate_json": json.dumps(legacy)})

    assert items[0]["tax_amount_calculated"] == 0.0
    assert "tax_amount_imported" not in items[0]


def _payment_intent(shipping: dict | None) -> SimpleNamespace:
    return SimpleNamespace(id="pi_1", shipping=shipping)


def test_destination_without_name_or_street_survives_to_the_paid_sale(
    payment_request: ResolvedPaymentRequest,
    estimate: models.TransactionEstimateResponse,
) -> None:
    payment_request.customer = CustomerInfo(name=None)
    payment_request.shipping_address = Address(state="CA", postal_code="94105")
    params, _ = build_payment_intent_params(payment_request, "est_1", estimate)
    assert "shipping" not in params

    addresses = build_addresses(_payment_intent(None), stripe_metadata_dict(params))

    assert addresses == [
        {
            "type": models.AddressType.SHIP_TO,
            "street_1": None,
            "street_2": None,
            "city": None,
            "state": "CA",
            "postal_code": "94105",
            "country": "US",
        }
    ]


def test_explicit_stripe_shipping_overrides_the_estimate_destination(
    payment_request: ResolvedPaymentRequest,
    estimate: models.TransactionEstimateResponse,
) -> None:
    params, _ = build_payment_intent_params(payment_request, "est_1", estimate)
    final = {
        "name": "Jane Doe",
        "address": {
            "line1": "1 Final Rd",
            "city": "Austin",
            "state": "TX",
            "postal_code": "78701",
            "country": "US",
        },
    }

    addresses = build_addresses(_payment_intent(final), stripe_metadata_dict(params))

    assert [(a["state"], a["postal_code"]) for a in addresses] == [("TX", "78701")]


def test_no_destination_anywhere_gives_no_address() -> None:
    assert build_addresses(_payment_intent(None), {}) == []


def test_malformed_estimate_destination_metadata_gives_no_address() -> None:
    assert (
        build_addresses(_payment_intent(None), {"estimate_destination": "not json"})
        == []
    )
