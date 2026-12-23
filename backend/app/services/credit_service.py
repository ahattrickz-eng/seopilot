"""Centralized Atomic Credit Management Service.

Guarantees:
- Atomic MySQL conditional deduction (`credits.remaining >= cost`) so concurrent requests
  can NEVER overspend or create negative credit balances.
- Two-phase Reserve -> Commit / Refund workflow so failed AI operations NEVER deduct net credits.
- Idempotency key support to prevent duplicate credit deductions on retried requests.
- Full immutable audit trail in `credit_transactions`.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from app.database.ids import ObjectId
from fastapi import HTTPException, status
from app.database.ids import ReturnDocument
from app.database.ids import DuplicateKeyError

from app.services.activity_log_service import log_system_event
from app.services.subscription_service import (
    ensure_user_saas_fields,
    get_credit_costs,
)


def serialize_credit_transaction(tx: dict) -> dict[str, Any]:
    return {
        "id": str(tx["_id"]),
        "user_id": tx.get("user_id", ""),
        "user_email": tx.get("user_email", ""),
        "operation_name": tx.get("operation_name", ""),
        "transaction_type": tx.get("transaction_type", "deduction"),
        "credits_before": int(tx.get("credits_before", 0)),
        "credits_deducted": int(tx.get("credits_deducted", 0)),
        "credits_added": int(tx.get("credits_added", 0)),
        "credits_after": int(tx.get("credits_after", 0)),
        "status": tx.get("status", "completed"),
        "source": tx.get("source", "web"),
        "error": tx.get("error", ""),
        "metadata": tx.get("metadata") or {},
        "created_at": tx.get("created_at"),
    }


def get_operation_cost(operation_name: str) -> int:
    costs = get_credit_costs()
    return int(costs.get(operation_name, 5))


def get_credit_balance(db, user_id: str) -> dict[str, Any]:
    user_doc = db.users.find_one({"_id": ObjectId(user_id)})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    user_doc = ensure_user_saas_fields(db, user_doc)
    credits = user_doc.get("credits") or {"initial": 0, "used": 0, "remaining": 0}
    return {
        "initial_credits": int(credits.get("initial", 0)),
        "used_credits": int(credits.get("used", 0)),
        "remaining_credits": max(0, int(credits.get("remaining", 0))),
        "plan": (user_doc.get("subscription") or {}).get("plan", "basic"),
        "credit_costs": get_credit_costs(),
    }


def get_credit_history(
    db,
    user_id: str,
    limit: int = 50,
    page: int = 1,
) -> dict[str, Any]:
    query = {"user_id": user_id}
    total = db.credit_transactions.count_documents(query)
    skip = (max(1, page) - 1) * limit
    docs = list(
        db.credit_transactions.find(query)
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    return {
        "transactions": [serialize_credit_transaction(d) for d in docs],
        "total": total,
        "page": page,
        "limit": limit,
    }


def reserve_credits(
    db,
    user_id: str,
    operation_name: str,
    *,
    cost: int | None = None,
    source: str = "web",
    idempotency_key: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Atomically reserve credits before executing an AI operation.

    Raises:
        HTTPException(402): Insufficient credits.
        HTTPException(409): Duplicate deduction prevented by idempotency_key.
    """
    debit = max(1, int(cost if cost is not None else get_operation_cost(operation_name)))
    user_oid = ObjectId(user_id)

    # 1. Prevent duplicate deductions if an idempotency key was supplied
    clean_idem = idempotency_key.strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None
    if clean_idem:
        existing_tx = db.credit_transactions.find_one({
            "user_id": user_id,
            "idempotency_key": clean_idem,
            "status": {"$in": ["pending", "completed"]},
        })
        if existing_tx:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Duplicate AI credit request detected and prevented.",
            )

    # 2. Ensure SaaS fields exist before atomic check
    user_doc = db.users.find_one({"_id": user_oid})
    if not user_doc:
        raise HTTPException(status_code=404, detail="User not found")
    user_doc = ensure_user_saas_fields(db, user_doc)

    # 3. Atomic conditional decrement — prevents negative balances & concurrent overspending
    updated_user = db.users.find_one_and_update(
        {
            "_id": user_oid,
            "credits.remaining": {"$gte": debit},
        },
        {
            "$inc": {
                "credits.remaining": -debit,
                "credits.used": debit,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    if not updated_user:
        remaining = int((user_doc.get("credits") or {}).get("remaining", 0))
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                f"Insufficient AI credits. This operation requires {debit} credit(s), "
                f"but you have {remaining} remaining. Please upgrade your plan."
            ),
        )

    credits_after = int(updated_user["credits"]["remaining"])
    credits_before = credits_after + debit
    now = datetime.now(timezone.utc)

    tx_doc: dict[str, Any] = {
        "user_id": user_id,
        "user_email": updated_user.get("email", ""),
        "operation_name": operation_name,
        "transaction_type": "deduction",
        "credits_before": credits_before,
        "credits_deducted": debit,
        "credits_added": 0,
        "credits_after": credits_after,
        "status": "pending",
        "source": source,
        "error": "",
        "metadata": metadata or {},
        "created_at": now,
    }
    if clean_idem:
        tx_doc["idempotency_key"] = clean_idem

    try:
        tx_res = db.credit_transactions.insert_one(tx_doc)
    except DuplicateKeyError:
        # Another concurrent request won the idempotency race — refund our reservation immediately
        db.users.update_one(
            {"_id": user_oid},
            {"$inc": {"credits.remaining": debit, "credits.used": -debit}},
        )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate AI credit request detected and prevented.",
        )

    tx_doc["_id"] = tx_res.inserted_id
    return {
        "transaction_id": str(tx_res.inserted_id),
        "user_id": user_id,
        "user_email": updated_user.get("email", ""),
        "operation_name": operation_name,
        "cost": debit,
        "credits_before": credits_before,
        "credits_after": credits_after,
        "source": source,
    }


def commit_reservation(db, reservation: dict[str, Any], extra_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Finalize a credit reservation after the AI operation succeeds."""
    tx_oid = ObjectId(reservation["transaction_id"])
    now = datetime.now(timezone.utc)
    update_fields: dict[str, Any] = {
        "status": "completed",
        "completed_at": now,
    }
    if extra_metadata:
        for k, v in extra_metadata.items():
            update_fields[f"metadata.{k}"] = v

    db.credit_transactions.update_one(
        {"_id": tx_oid, "status": "pending"},
        {"$set": update_fields},
    )

    log_system_event(
        "credit_transaction",
        f"Deducted {reservation['cost']} credits for {reservation['operation_name']}",
        user_id=reservation["user_id"],
        user_email=reservation.get("user_email"),
        source=reservation.get("source", "web"),
        metadata={
            "transaction_id": reservation["transaction_id"],
            "operation_name": reservation["operation_name"],
            "credits_before": reservation["credits_before"],
            "credits_deducted": reservation["cost"],
            "credits_after": reservation["credits_after"],
            "status": "completed",
        },
        db=db,
    )
    return reservation


def refund_reservation(db, reservation: dict[str, Any], reason: str = "") -> None:
    """Atomically refund a pending credit reservation when an AI operation fails.

    Uses a conditional status flip (`pending` -> `failed_refunded`) so a reservation
    can NEVER be refunded twice.
    """
    tx_oid = ObjectId(reservation["transaction_id"])
    now = datetime.now(timezone.utc)

    flipped = db.credit_transactions.find_one_and_update(
        {"_id": tx_oid, "status": "pending"},
        {
            "$set": {
                "status": "failed_refunded",
                "credits_deducted": 0,
                "credits_after": reservation["credits_before"],
                "error": str(reason)[:500],
                "refunded_at": now,
            }
        },
        return_document=ReturnDocument.AFTER,
    )

    if not flipped:
        return

    debit = int(reservation["cost"])
    db.users.update_one(
        {"_id": ObjectId(reservation["user_id"])},
        {
            "$inc": {
                "credits.remaining": debit,
                "credits.used": -debit,
            }
        },
    )

    log_system_event(
        "credit_transaction",
        f"Refunded {debit} credits after failed {reservation['operation_name']}",
        user_id=reservation["user_id"],
        user_email=reservation.get("user_email"),
        severity="warning",
        source=reservation.get("source", "web"),
        metadata={
            "transaction_id": reservation["transaction_id"],
            "operation_name": reservation["operation_name"],
            "credits_refunded": debit,
            "reason": str(reason)[:300],
            "status": "failed_refunded",
        },
        db=db,
    )


def waive_charge(reservation: dict[str, Any], reason: str) -> None:
    """Inside credit_protected_operation: give the result for free (no AI answer was used)."""
    reservation["waived"] = reason


@contextmanager
def credit_protected_operation(
    db,
    user_id: str,
    operation_name: str,
    *,
    cost: int | None = None,
    source: str = "web",
    idempotency_key: str | None = None,
    metadata: dict[str, Any] | None = None,
):
    """Context manager that reserves credits atomically, commits on success, and refunds on any error."""
    reservation = reserve_credits(
        db,
        user_id,
        operation_name,
        cost=cost,
        source=source,
        idempotency_key=idempotency_key,
        metadata=metadata,
    )
    try:
        yield reservation
    except Exception as err:
        refund_reservation(db, reservation, reason=str(err))
        raise
    else:
        if reservation.get("waived"):
            refund_reservation(db, reservation, reason=reservation["waived"])
            reservation["credits_after"] += reservation["cost"]
            reservation["cost"] = 0
        else:
            # "usage" holds the AI engine and token counts, kept for the admin credit ledger.
            commit_reservation(db, reservation, reservation.get("usage"))
