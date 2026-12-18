import hashlib
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Any

import stripe
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.settings import settings

logger = logging.getLogger(__name__)

# Only matters if a worker dies mid-checkout; otherwise the lock is released at once.
CHECKOUT_LOCK_SECONDS = 120


class PaymentService:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._db = db

    async def create_checkout_session(self, user_id: str) -> str:
        stripe.api_key = settings.STRIPE_SECRET_KEY

        # Stripe can't check and create in one step, so two requests at once
        # could both find nothing open and both open a session.
        async with self._checkout_lock(user_id):
            return await self._open_checkout(user_id)

    @asynccontextmanager
    async def _checkout_lock(self, user_id: str) -> AsyncIterator[None]:
        now = time.time()
        until = now + CHECKOUT_LOCK_SECONDS
        user = {"_id": ObjectId(user_id)}
        claimed = await self._db.users.update_one(
            {
                **user,
                "$or": [
                    {"checkout_locked_until": {"$exists": False}},
                    {"checkout_locked_until": {"$lt": now}},
                ],
            },
            {"$set": {"checkout_locked_until": until}},
        )
        if not claimed.matched_count:
            raise ValueError("Checkout is already being opened. Please try again.")
        try:
            yield
        finally:
            # Only our own lock: it may have expired and been taken over.
            await self._db.users.update_one(
                {**user, "checkout_locked_until": until},
                {"$unset": {"checkout_locked_until": ""}},
            )

    async def _open_checkout(self, user_id: str) -> str:
        doc = await self._db.users.find_one({"_id": ObjectId(user_id)})
        if doc is None:
            raise ValueError("User not found")
        # From the database, not the JWT, which can be up to a week old.
        if doc["is_paid"]:
            raise ValueError("You already have an active subscription")

        customer_id = doc.get("stripe_customer_id") or await self._create_customer(doc)

        # Two checkout tabs would be two subscriptions, so only the newest works.
        sessions = await stripe.checkout.Session.list_async(
            customer=customer_id, status="open", limit=100
        )
        for open_session in sessions.data:
            # Refused if it was paid or expired in the meantime; the check below
            # catches the former.
            with suppress(stripe.InvalidRequestError):
                await stripe.checkout.Session.expire_async(open_session.id)

        # Paid a moment ago, and the webhook hasn't arrived yet.
        if await self._open_subscriptions(customer_id):
            raise ValueError("You already have an active subscription")

        session = await stripe.checkout.Session.create_async(
            customer=customer_id,
            payment_method_types=["card"],
            mode="subscription",
            line_items=[
                {
                    "price_data": {
                        "currency": "usd",
                        "product_data": {"name": "File Linker Pro"},
                        "unit_amount": 200,
                        "recurring": {"interval": "month"},
                    },
                    "quantity": 1,
                }
            ],
            metadata={"user_id": user_id},
            subscription_data={"metadata": {"user_id": user_id}},
            success_url=settings.STRIPE_SUCCESS_URL,
            cancel_url=settings.STRIPE_CANCEL_URL,
        )
        return str(session.url)

    async def _create_customer(self, doc: dict[str, Any]) -> str:
        user_id = str(doc["_id"])
        email_hash = hashlib.sha256(doc["email"].encode()).hexdigest()[:16]
        customer = await stripe.Customer.create_async(
            email=doc["email"],
            metadata={"user_id": user_id},
            # Parallel requests get the same customer back. Stripe rejects a key
            # reused with other parameters, so it has to change with the email.
            idempotency_key=f"customer-{user_id}-{email_hash}",
        )
        await self._db.users.update_one(
            {"_id": doc["_id"]}, {"$set": {"stripe_customer_id": customer.id}}
        )
        return str(customer.id)

    @staticmethod
    async def _open_subscriptions(customer_id: str) -> list[str]:
        """Ids of everything that bills, or may start to again (e.g. past due)."""
        # Without `status`, Stripe returns all but the canceled ones.
        page = await stripe.Subscription.list_async(customer=customer_id, limit=100)
        return [
            s.id
            for s in page.data
            if s.status not in ("incomplete", "incomplete_expired")
        ]

    async def handle_webhook(self, payload: bytes, sig_header: str) -> None:
        stripe.api_key = settings.STRIPE_SECRET_KEY

        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, settings.STRIPE_WEBHOOK_SECRET
            )
        except (ValueError, stripe.error.SignatureVerificationError):  # type: ignore[attr-defined]
            return

        if event["type"] == "checkout.session.completed":
            session = event["data"]["object"]
            user_id = session.get("metadata", {}).get("user_id")
            customer_id = session.get("customer")
            if user_id:
                update: dict[str, object] = {"is_paid": True}
                if customer_id:
                    update["stripe_customer_id"] = customer_id
                await self._db.users.update_one(
                    {"_id": ObjectId(user_id)}, {"$set": update}
                )

        elif event["type"] == "customer.subscription.deleted":
            subscription = event["data"]["object"]
            customer_id = subscription.get("customer")
            # Still paying for another one means still Pro.
            if customer_id and not await self._open_subscriptions(customer_id):
                await self._db.users.update_one(
                    {"stripe_customer_id": customer_id}, {"$set": {"is_paid": False}}
                )

    async def cancel_subscription(self, user_id: str) -> None:
        stripe.api_key = settings.STRIPE_SECRET_KEY

        doc = await self._db.users.find_one({"_id": ObjectId(user_id)})
        if doc is None or not doc.get("stripe_customer_id"):
            raise ValueError("No active subscription found")

        subscriptions = await self._open_subscriptions(doc["stripe_customer_id"])
        # Paid here but not in Stripe means a missed webhook: still downgrade.
        if not subscriptions and not doc["is_paid"]:
            raise ValueError("No active subscription found")

        for subscription_id in subscriptions:
            await stripe.Subscription.cancel_async(subscription_id)

        # Keep the customer: the next checkout reuses it.
        await self._db.users.update_one(
            {"_id": ObjectId(user_id)}, {"$set": {"is_paid": False}}
        )
