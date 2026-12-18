"""One subscription per user, and canceling stops all of them. Stripe is mocked."""

import time
from types import SimpleNamespace
from typing import Any

import pytest
import stripe
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient

from src.domain.services.payment import PaymentService


class FakeStripe:
    def __init__(self) -> None:
        self.customers: list[dict[str, Any]] = []
        self.sessions: dict[str, dict[str, Any]] = {}
        self.subscriptions: dict[str, dict[str, str]] = {}

    async def create_customer(self, **params: Any) -> SimpleNamespace:
        self.customers.append(params)
        return SimpleNamespace(id=f"cus_{len(self.customers)}")

    async def create_session(self, **params: Any) -> SimpleNamespace:
        session_id = f"cs_{len(self.sessions) + 1}"
        self.sessions[session_id] = {"customer": params["customer"], "status": "open"}
        return SimpleNamespace(id=session_id, url=f"https://stripe.test/{session_id}")

    async def list_sessions(
        self, customer: str, status: str, limit: int
    ) -> SimpleNamespace:
        return SimpleNamespace(
            data=[
                SimpleNamespace(id=session_id)
                for session_id, s in self.sessions.items()
                if s["customer"] == customer and s["status"] == status
            ]
        )

    async def expire_session(self, session_id: str) -> None:
        self.sessions[session_id]["status"] = "expired"

    async def list_subscriptions(self, customer: str, limit: int) -> SimpleNamespace:
        return SimpleNamespace(
            data=[
                SimpleNamespace(id=sub_id, status=s["status"])
                for sub_id, s in self.subscriptions.items()
                if s["customer"] == customer and s["status"] != "canceled"
            ]
        )

    async def cancel_subscription(self, sub_id: str) -> None:
        self.subscriptions[sub_id]["status"] = "canceled"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeStripe:
    fake = FakeStripe()
    session = stripe.checkout.Session
    monkeypatch.setattr(stripe.Customer, "create_async", fake.create_customer)
    monkeypatch.setattr(session, "create_async", fake.create_session)
    monkeypatch.setattr(session, "list_async", fake.list_sessions)
    monkeypatch.setattr(session, "expire_async", fake.expire_session)
    monkeypatch.setattr(stripe.Subscription, "list_async", fake.list_subscriptions)
    monkeypatch.setattr(stripe.Subscription, "cancel_async", fake.cancel_subscription)
    return fake


async def _checkout(user: AuthedClient) -> int:
    return (await user.client.post("/api/payment/checkout/")).status_code


async def _set_user(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    user: AuthedClient,
    **fields: Any,
) -> None:
    await db.users.update_one({"_id": ObjectId(user.user_id)}, {"$set": fields})


async def test_checkout_is_refused_when_already_paid(
    client_a_paid: AuthedClient, fake: FakeStripe
) -> None:
    response = await client_a_paid.client.post("/api/payment/checkout/")

    assert response.status_code == 400
    assert response.json() == {"error": "You already have an active subscription"}
    assert fake.sessions == {}


async def test_checkout_is_refused_when_paid_but_the_webhook_is_late(
    client_a: AuthedClient, fake: FakeStripe
) -> None:
    assert await _checkout(client_a) == 200
    fake.sessions["cs_1"]["status"] = "complete"
    fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "active"}

    assert await _checkout(client_a) == 400


async def test_second_checkout_reuses_the_customer_and_closes_the_first(
    client_a: AuthedClient, fake: FakeStripe
) -> None:
    assert await _checkout(client_a) == 200
    assert await _checkout(client_a) == 200

    assert len(fake.customers) == 1
    assert [s["status"] for s in fake.sessions.values()] == ["expired", "open"]


async def test_abandoned_first_payment_does_not_block_checkout(
    client_a: AuthedClient, fake: FakeStripe
) -> None:
    await _checkout(client_a)
    fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "incomplete"}

    assert await _checkout(client_a) == 200


async def test_cancel_leaves_nothing_billing(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")
    fake.subscriptions = {
        "sub_1": {"customer": "cus_1", "status": "active"},
        "sub_2": {"customer": "cus_1", "status": "past_due"},
        "other": {"customer": "cus_2", "status": "active"},
    }

    response = await client_a_paid.client.post("/api/payment/cancel/")

    assert response.status_code == 204
    statuses = {k: s["status"] for k, s in fake.subscriptions.items()}
    assert statuses == {"sub_1": "canceled", "sub_2": "canceled", "other": "active"}
    user = await db.users.find_one({"_id": ObjectId(client_a_paid.user_id)})
    assert user["is_paid"] is False


async def test_user_can_subscribe_again_after_canceling(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")
    fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "active"}
    await client_a_paid.client.post("/api/payment/cancel/")

    assert await _checkout(client_a_paid) == 200
    assert fake.customers == []
    assert fake.sessions["cs_1"]["customer"] == "cus_1"


async def test_cancel_without_a_subscription_is_a_400(
    client_a: AuthedClient, fake: FakeStripe
) -> None:
    response = await client_a.client.post("/api/payment/cancel/")
    assert response.status_code == 400


async def test_session_paid_while_being_replaced_is_not_paid_twice(
    client_a: AuthedClient, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _checkout(client_a)

    async def already_paid(session_id: str) -> None:
        fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "active"}
        raise stripe.InvalidRequestError("Session is complete", param=None)

    monkeypatch.setattr(stripe.checkout.Session, "expire_async", already_paid)

    assert await _checkout(client_a) == 400
    assert len(fake.sessions) == 1


@pytest.mark.parametrize(("other_status", "paid"), [("active", True), (None, False)])
async def test_deleted_subscription_downgrades_only_when_it_was_the_last(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
    other_status: str | None,
    paid: bool,
) -> None:
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")
    if other_status:
        fake.subscriptions["sub_2"] = {"customer": "cus_1", "status": other_status}
    event = {
        "type": "customer.subscription.deleted",
        "data": {"object": {"customer": "cus_1"}},
    }
    monkeypatch.setattr(stripe.Webhook, "construct_event", lambda *args: event)

    await PaymentService(db).handle_webhook(b"", "")

    user = await db.users.find_one({"_id": ObjectId(client_a_paid.user_id)})
    assert user["is_paid"] is paid


async def test_simultaneous_checkouts_open_only_one_session(
    client_a: AuthedClient, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    rival: list[int] = []

    async def rival_arrives(**params: Any) -> SimpleNamespace:
        if not rival:
            rival.append(0)
            rival[0] = await _checkout(client_a)
        return await fake.list_sessions(**params)

    monkeypatch.setattr(stripe.checkout.Session, "list_async", rival_arrives)

    assert await _checkout(client_a) == 200
    assert rival == [400]
    assert len(fake.sessions) == 1


async def test_checkout_lock_left_by_a_dead_worker_expires(
    client_a: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _set_user(db, client_a, checkout_locked_until=time.time() + 60)
    assert await _checkout(client_a) == 400

    await _set_user(db, client_a, checkout_locked_until=time.time() - 1)
    assert await _checkout(client_a) == 200


async def test_stripe_outage_is_a_503_and_checkout_can_be_retried(
    client_a: AuthedClient, fake: FakeStripe, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(**params: Any) -> None:
        raise stripe.APIConnectionError("Stripe is down")

    with monkeypatch.context() as outage:
        outage.setattr(stripe.checkout.Session, "create_async", down)
        assert await _checkout(client_a) == 503

    assert await _checkout(client_a) == 200


async def test_failed_cancel_is_a_503_and_keeps_the_user_paid(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def down(sub_id: str) -> None:
        raise stripe.APIConnectionError("Stripe is down")

    monkeypatch.setattr(stripe.Subscription, "cancel_async", down)
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")
    fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "active"}

    response = await client_a_paid.client.post("/api/payment/cancel/")

    assert response.status_code == 503
    user = await db.users.find_one({"_id": ObjectId(client_a_paid.user_id)})
    assert user["is_paid"] is True


async def test_canceling_twice_is_a_400(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")
    fake.subscriptions["sub_1"] = {"customer": "cus_1", "status": "active"}

    statuses = [
        (await client_a_paid.client.post("/api/payment/cancel/")).status_code
        for _ in range(2)
    ]

    assert statuses == [204, 400]


async def test_cancel_downgrades_when_stripe_has_nothing_left(
    client_a_paid: AuthedClient,
    fake: FakeStripe,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _set_user(db, client_a_paid, stripe_customer_id="cus_1")

    response = await client_a_paid.client.post("/api/payment/cancel/")

    assert response.status_code == 204
    user = await db.users.find_one({"_id": ObjectId(client_a_paid.user_id)})
    assert user["is_paid"] is False
