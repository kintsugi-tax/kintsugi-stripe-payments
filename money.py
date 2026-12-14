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


# https://support.stripe.com/questions/which-payments-methods-and-products-are-available-in-the-uae
_THREE_DECIMAL = frozenset({"BHD", "JOD", "KWD", "OMR", "TND"})


def _scale(currency: str) -> int:
    code = currency.upper()
    if code in _ZERO_DECIMAL:
        return 1
    if code in _THREE_DECIMAL:
        return 1000
    return 100


def minor_unit_step(currency: str) -> int:
    return 10 if currency.upper() in _THREE_DECIMAL else 1


def to_minor_units(amount: str | float, currency: str) -> int:
    scaled = Decimal(str(amount)) * _scale(currency)
    # Stripe requires three-decimal charge amounts to end in 0.
    quantum = Decimal("1E1") if currency.upper() in _THREE_DECIMAL else Decimal("1")
    return int(scaled.quantize(quantum, rounding=ROUND_HALF_UP))


def from_minor_units(amount: int, currency: str) -> float:
    return amount / _scale(currency)
