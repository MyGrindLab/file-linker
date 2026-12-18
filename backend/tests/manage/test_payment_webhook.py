"""Stripe webhook: only correctly signed events change a user's plan."""

import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from bson import ObjectId
from httpx import AsyncClient, Response
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient

from src.core.settings import settings

SECRET = "whsec_test"


@pytest.fixture(autouse=True)
def _webhook_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", SECRET)


async def _send(
    client: AsyncClient, event_type: str, obj: dict[str, Any], secret: str = SECRET
) -> Response:
    payload = json.dumps(
        {
            "id": "evt_1",
            "object": "event",
            "type": event_type,
            "data": {"object": obj},
        }
    )
    timestamp = int(time.time())
    signature = hmac.new(
        secret.encode(), f"{timestamp}.{payload}".encode(), hashlib.sha256
    ).hexdigest()
    return await client.post(
        "/api/payment/webhook/",
        content=payload,
        headers={"stripe-signature": f"t={timestamp},v1={signature}"},
    )


def _checkout_completed(user_id: str) -> dict[str, Any]:
    return {
        "id": "cs_1",
        "object": "checkout.session",
        "customer": "cus_1",
        "metadata": {"user_id": user_id},
    }


async def _user(db: AsyncIOMotorDatabase, user_id: str) -> dict[str, Any]:  # type: ignore[type-arg]
    doc: dict[str, Any] = await db.users.find_one({"_id": ObjectId(user_id)})
    return doc


async def test_checkout_completed_upgrades_the_user(
    client: AsyncClient,
    client_a: AuthedClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    response = await _send(
        client, "checkout.session.completed", _checkout_completed(client_a.user_id)
    )

    assert response.status_code == 200
    user = await _user(db, client_a.user_id)
    assert user["is_paid"] is True
    assert user["stripe_customer_id"] == "cus_1"


async def test_wrongly_signed_event_changes_nothing(
    client: AsyncClient,
    client_a: AuthedClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _send(
        client,
        "checkout.session.completed",
        _checkout_completed(client_a.user_id),
        secret="whsec_forged",
    )

    assert (await _user(db, client_a.user_id))["is_paid"] is False


async def test_subscription_deleted_downgrades_the_user(
    client: AsyncClient,
    client_a_paid: AuthedClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def none_left(**params: Any) -> SimpleNamespace:
        return SimpleNamespace(data=[])

    monkeypatch.setattr(stripe.Subscription, "list_async", none_left)
    await db.users.update_one(
        {"_id": ObjectId(client_a_paid.user_id)},
        {"$set": {"stripe_customer_id": "cus_1"}},
    )

    await _send(
        client,
        "customer.subscription.deleted",
        {"id": "sub_1", "object": "subscription", "customer": "cus_1"},
    )

    assert (await _user(db, client_a_paid.user_id))["is_paid"] is False
