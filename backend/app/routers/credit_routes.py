"""Credit Management API routes."""

from fastapi import APIRouter, Depends, Query

from app.authentication.dependencies import get_current_user
from app.database.connection import get_database
from app.services.credit_service import get_credit_balance, get_credit_history


router = APIRouter(prefix="/credits", tags=["Credit Management"])


@router.get("/balance")
def credit_balance(current_user: dict = Depends(get_current_user)):
    """Return the authenticated user's remaining, used, and initial AI credits."""
    db = get_database()
    balance = get_credit_balance(db, current_user["id"])
    return {
        **balance,
        "subscription_status": current_user["subscription"]["status"],
        "effective_plan": current_user["subscription"]["effective_plan"],
    }


@router.get("/history")
def credit_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: dict = Depends(get_current_user),
):
    """Return the authenticated user's complete credit transaction history."""
    db = get_database()
    return get_credit_history(db, current_user["id"], limit=limit, page=page)
