import json
from datetime import UTC, datetime
from types import SimpleNamespace

from kintsugi_tax_platform_sdk import models

from tax import ESTIMATE_ITEMS_METADATA_KEY, compact_estimate_item
from transaction_sync import build_transaction_items_from_metadata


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
