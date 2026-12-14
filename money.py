"""Convert major currency units to Stripe charge amounts and back."""

from decimal import ROUND_HALF_UP, Decimal

# https://docs.stripe.com/currencies#zero-decimal
# ISK and UGX retain a factor of 100 for API compatibility. HUF and TWD
# have special payout rules only, which do not apply to charges.
_ZERO_DECIMAL = frozenset(
    [
        "BIF",
        "CLP",
        "DJF",
        "GNF",
        "JPY",
        "KMF",
        "KRW",
        "MGA",
        "PYG",
        "RWF",
        "VND",
        "VUV",
        "XAF",
        "XOF",
        "XPF",
    ]
)


def _scale(currency: str) -> int:
    return 1 if currency.upper() in _ZERO_DECIMAL else 100


def to_minor_units(amount: str | float, currency: str) -> int:
    scaled = Decimal(str(amount)) * _scale(currency)
    return int(scaled.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_minor_units(amount: int, currency: str) -> float:
    return amount / _scale(currency)
