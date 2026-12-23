"""Subscription and Pricing Management API routes."""

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from typing import Literal

from app.authentication.dependencies import get_current_user
from app.config.settings import settings
from app.database.connection import get_database
from app.services import payment_service
from app.services.subscription_service import (
    activate_subscription,
    get_credit_costs,
    get_plan_catalog,
)


router = APIRouter(prefix="/subscription", tags=["Subscription & Pricing"])


class UpgradeSubscriptionRequest(BaseModel):
    plan: str = Field(min_length=3, max_length=32)
    billing_cycle: str = Field(default="monthly", max_length=20)


class CheckoutRequest(BaseModel):
    plan: Literal["professional", "business"]
    billing_cycle: Literal["monthly", "annual"] = "monthly"


class ConfirmRequest(BaseModel):
    razorpay_order_id: str = Field(max_length=64)
    razorpay_payment_id: str = Field(pattern=r"^[A-Za-z0-9_]{1,64}$")
    razorpay_signature: str = Field(max_length=256)


@router.get("/plans")
def list_subscription_plans():
    """Return all configurable subscription plans and AI credit operation costs."""
    catalog = get_plan_catalog()
    return {
        "plans": [
            catalog["basic"],
            catalog["professional"],
            catalog["business"],
        ],
        "credit_costs": get_credit_costs(),
        "currency": catalog["basic"]["currency"],
        "payments_ready": payment_service.payments_ready(),
    }


@router.get("/current")
def get_current_subscription(current_user: dict = Depends(get_current_user)):
    """Return the authenticated user's active subscription, usage quotas, and features."""
    db = get_database()
    websites_count = db.websites.count_documents({"user_id": current_user["id"]})
    reports_count = db.reports.count_documents({"user_id": current_user["id"]})

    sub = current_user["subscription"]
    limits = sub["limits"]

    return {
        "subscription": sub,
        "credits": current_user["credits"],
        "usage": {
            "websites_used": websites_count,
            "websites_limit": limits["max_websites"],
            "reports_used": reports_count,
            "reports_limit": limits["max_reports"],
        },
        "credit_costs": get_credit_costs(),
    }


@router.post("/upgrade")
def upgrade_subscription(
    data: UpgradeSubscriptionRequest,
    current_user: dict = Depends(get_current_user),
):
    """Switch to Basic. Paid plans go through /checkout; without payment keys they can only be
    switched on directly in development."""
    if data.plan.strip().lower() != "basic":
        if payment_service.payments_ready():
            raise HTTPException(402, "Please pay for this plan first")
        if str(settings.ENVIRONMENT).lower() != "development":
            raise HTTPException(503, "Online payment is not set up yet. Please contact support")
    db = get_database()
    result = activate_subscription(
        db=db,
        user_id=current_user["id"],
        target_plan=data.plan,
        billing_cycle=data.billing_cycle,
    )
    return {
        "message": f"Subscription updated to {result['subscription']['plan_name']} plan successfully.",
        "subscription": result["subscription"],
        "credits": result["credits"],
    }


@router.post("/checkout")
def start_checkout(data: CheckoutRequest, current_user: dict = Depends(get_current_user)):
    """Create a payment order. The price always comes from the server."""
    return payment_service.start_checkout(get_database(), current_user, data.plan, data.billing_cycle)


@router.post("/checkout/confirm")
def confirm_checkout(data: ConfirmRequest, current_user: dict = Depends(get_current_user)):
    result = payment_service.confirm_checkout(
        get_database(), current_user, data.razorpay_order_id, data.razorpay_payment_id, data.razorpay_signature)
    return {"message": "Payment received. Your plan is active.", "activated": result is not None}


@router.post("/webhook")
async def payment_webhook(request: Request):
    """Called by Razorpay (event payment.captured). Protected by its signature."""
    body = await request.body()
    try:
        event = json.loads(body)
    except ValueError:
        raise HTTPException(400, "Not valid JSON")
    if not isinstance(event, dict):
        raise HTTPException(400, "Not valid JSON")
    await run_in_threadpool(payment_service.handle_webhook, get_database(), body,
                            request.headers.get("x-razorpay-signature", ""), event)
    return {"status": "ok"}
