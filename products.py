from fastapi import HTTPException
from stripe import StripeClient

from money import from_minor_units
from schemas import LineItem

SUBSCRIPTION_STRIPE_PRODUCT_ID = "prod_UgD3LBtYfUIjrU"
SUBSCRIPTION_PRODUCT_NAME = "Kintsugi Monthly Subscription"


async def get_subscription_line_item(
    stripe_client: StripeClient, currency: str
) -> LineItem:
    product = await stripe_client.v1.products.retrieve_async(
        SUBSCRIPTION_STRIPE_PRODUCT_ID
    )
    default_price = product.default_price
    if default_price is None:
        raise ValueError(
            f"Stripe product {SUBSCRIPTION_STRIPE_PRODUCT_ID} has no default price"
        )
    price_id = default_price if isinstance(default_price, str) else default_price.id
    price = await stripe_client.v1.prices.retrieve_async(price_id)

    if price.unit_amount is None:
        raise ValueError(f"Stripe price {price_id} has no unit_amount")

    if price.currency.lower() != currency.lower():
        raise HTTPException(
            status_code=422, detail="Currency must match the default Stripe price"
        )

    return LineItem(
        external_product_id=product.id,
        product_name=product.name or SUBSCRIPTION_PRODUCT_NAME,
        amount=from_minor_units(price.unit_amount, price.currency),
        quantity=1,
    )
