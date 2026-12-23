from app.database.ids import ObjectId
from app.database.ids import InvalidId
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.ai_engine.ai_client import AIUnavailable, ai_is_configured
from app.ai_engine.ai_solver import (
    ask_seo_assistant,
    fix_source_code_with_ai,
    solve_website_issues,
)
from app.ai_engine.html_fixer import (
    analyze_and_suggest_fixes,
    apply_selected_suggestions_and_validate,
)
from app.ai_engine.recommendation_service import generate_recommendations
from app.authentication.dependencies import get_current_user
from app.crawler.request_fetcher import fetch_page
from app.database.connection import get_database
from app.services.activity_log_service import log_system_event
from app.services.credit_service import credit_protected_operation, waive_charge
from app.auto_fixer.platforms import PLATFORMS
from app.services.module_access import require_module_allowed
from app.seo_analyzer.optimization_modules import build_module_fix_request
from app.services.subscription_service import enforce_ai_feature_access, get_credit_costs
from app.utils.logger import logger
from app.utils.security import is_safe_public_url

router = APIRouter(
    prefix="/ai",
    tags=["AI SEO Solver & Recommendations"],
)


class WebsiteAiRequest(BaseModel):
    website_id: str = Field(min_length=1)


class AskAiRequest(BaseModel):
    website_id: str = Field(min_length=1)
    question: str = Field(min_length=3, max_length=1000)


class FixSourceCodeRequest(BaseModel):
    website_id: str = Field(min_length=1)
    source_code: str = Field(min_length=10, max_length=120000)
    file_name: str = Field(default="", max_length=200)


class AnalyzeCodeRequest(BaseModel):
    website_id: str = Field(min_length=1)
    source_code: str = Field(min_length=10, max_length=250000)
    page_url: str = Field(default="", max_length=500)


class ApplyFixesRequest(BaseModel):
    website_id: str = Field(min_length=1)
    source_code: str = Field(min_length=10, max_length=250000)
    page_url: str = Field(default="", max_length=500)
    accepted_suggestions: list[dict] = Field(default_factory=list)


class FetchPageHtmlRequest(BaseModel):
    website_id: str = Field(min_length=1)
    page_url: str = Field(min_length=4, max_length=500)


def _get_website_and_latest_report(website_id: str, user_id: str):
    db = get_database()

    try:
        website_object_id = ObjectId(website_id)
    except (InvalidId, TypeError):
        raise HTTPException(status_code=400, detail="Invalid website ID")

    website = db.websites.find_one({
        "_id": website_object_id,
        "user_id": user_id,
    })
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")

    report = db.reports.find_one(
        {
            "website_id": website_id,
            "user_id": user_id,
        },
        sort=[("created_at", -1)],
    )
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Please analyse the website first",
        )

    # The AI tools write for the technology the customer chose, like the ready-made fixes do.
    chosen = PLATFORMS.get(website.get("fix_platform") or "")
    if chosen:
        report["technologies"] = {**(report.get("technologies") or {}), "primary_platform": chosen["name"]}

    return website, report


def _report_pages(db, report: dict) -> list[dict]:
    return list(db.report_pages.find({"report_id": str(report["_id"])}))


def _usage(result: dict) -> dict:
    return {key: result[key] for key in ("engine", "input_tokens", "output_tokens")}


def _ai_error(db, operation: str, error: Exception, website: dict, user: dict) -> HTTPException:
    """Log the real cause for the admin and give the customer a plain message."""
    unavailable = isinstance(error, AIUnavailable)
    cause = "; ".join(error.reasons) if unavailable else type(error).__name__
    if not unavailable:
        logger.exception("AI operation %s failed", operation)
    log_system_event(
        "api_error",
        f"AI request failed for {website['url']}: {cause}",
        user_id=user["id"],
        user_email=user.get("email"),
        severity="error",
        metadata={"operation": operation, "website_id": str(website["_id"])},
        db=db,
    )
    if unavailable:
        return HTTPException(status_code=503, detail=str(error))
    return HTTPException(status_code=502, detail="Something went wrong with the AI request. No credits were used.")


@router.get("/status")
def ai_status(current_user: dict = Depends(get_current_user)):
    """Whether an AI key is set (the key itself is checked in Platform Settings) and what each tool costs."""
    return {"configured": ai_is_configured(), "credit_costs": get_credit_costs()}


@router.post("/solve")
def solve_with_ai(
    data: WebsiteAiRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    enforce_ai_feature_access(current_user, feature_key="ai_seo_optimization")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )
    db = get_database()

    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_solve",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id, "website_url": website["url"]},
        ) as res:
            result = solve_website_issues(
                website_url=website["url"],
                score=report.get("score", 0),
                issues=report.get("issues", []),
                pages=_report_pages(db, report),
                report=report,
            )
            res["usage"] = _usage(result)
    except HTTPException:
        raise
    except Exception as error:
        raise _ai_error(db, "ai_solve", error, website, current_user)

    log_system_event(
        "ai_request",
        f"AI SEO plan generated for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={
            "operation": "ai_solve",
            "website_id": data.website_id,
            **_usage(result),
            "credits_deducted": res["cost"],
        },
        db=db,
    )

    return {
        "message": "AI SEO solutions generated successfully",
        "website_id": data.website_id,
        "website_url": website["url"],
        "current_score": report.get("score", 0),
        "engine": result["engine"],
        "solution": result["solution"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


class ModuleFixRequest(BaseModel):
    website_id: str = Field(min_length=1)
    module_id: str = Field(min_length=2, max_length=20)
    check_id: str | None = Field(default=None, max_length=40)


@router.post("/module-fix")
def ai_module_fix(
    data: ModuleFixRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    """AI action plan for one optimization module (or one check inside it)."""
    enforce_ai_feature_access(current_user, feature_key="ai_seo_optimization")
    require_module_allowed(get_database(), current_user, data.module_id)
    website, report = _get_website_and_latest_report(data.website_id, current_user["id"])
    module = ((report.get("optimization_modules") or {}).get("results") or {}).get(data.module_id)
    if not module:
        raise HTTPException(status_code=404, detail="This module was not part of the latest audit. Run an audit with it selected.")

    try:
        issues, question = build_module_fix_request(module, data.check_id)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    db = get_database()
    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_ask",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id, "module": data.module_id, "check": data.check_id},
        ) as res:
            result = ask_seo_assistant(
                website_url=website["url"],
                score=module.get("score") or 0,
                issues=issues,
                question=question,
                pages=_report_pages(db, report),
                technologies=report.get("technologies"),
            )
            res["usage"] = _usage(result)
    except HTTPException:
        raise
    except Exception as error:
        raise _ai_error(db, "ai_module_fix", error, website, current_user)

    log_system_event(
        "ai_request",
        f"AI {module['short']} fix plan for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"operation": "ai_module_fix", "website_id": data.website_id, "module": data.module_id,
                  "credits_deducted": res["cost"]},
        db=db,
    )
    return {
        "module_id": data.module_id,
        "check_id": data.check_id,
        "engine": result["engine"],
        "answer": result["answer"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.post("/ask")
def ask_about_website(
    data: AskAiRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    enforce_ai_feature_access(current_user, feature_key="premium_ai_tools")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )
    db = get_database()

    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_ask",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id},
        ) as res:
            result = ask_seo_assistant(
                website_url=website["url"],
                score=report.get("score", 0),
                issues=report.get("issues", []),
                question=data.question.strip(),
                pages=_report_pages(db, report),
                technologies=report.get("technologies"),
            )
            res["usage"] = _usage(result)
    except HTTPException:
        raise
    except Exception as error:
        raise _ai_error(db, "ai_ask", error, website, current_user)

    log_system_event(
        "ai_request",
        f"AI assistant answered query for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"operation": "ai_ask", "website_id": data.website_id, "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "website_id": data.website_id,
        "engine": result["engine"],
        "answer": result["answer"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.post("/fix-code")
def fix_pasted_code(
    data: FixSourceCodeRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    enforce_ai_feature_access(current_user, feature_key="ai_seo_optimization")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )
    db = get_database()

    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_fix_code",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id, "file_name": data.file_name.strip()},
        ) as res:
            result = fix_source_code_with_ai(
                website_url=website["url"],
                source_code=data.source_code,
                issues=report.get("issues", []),
                file_name=data.file_name.strip(),
                technologies=report.get("technologies"),
            )
            res["usage"] = _usage(result)
    except HTTPException:
        raise
    except Exception as error:
        raise _ai_error(db, "ai_fix_code", error, website, current_user)

    log_system_event(
        "ai_request",
        f"AI code optimization completed for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"operation": "ai_fix_code", "website_id": data.website_id, "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "message": "Source code corrected successfully",
        "website_id": data.website_id,
        "website_url": website["url"],
        "engine": result["engine"],
        "fixed_code": result["fixed_code"],
        "changes_made": result["changes_made"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }


@router.post("/page-html")
def fetch_crawled_page_html(
    data: FetchPageHtmlRequest,
    current_user: dict = Depends(get_current_user),
):
    enforce_ai_feature_access(current_user, feature_key="premium_ai_tools")
    website, _ = _get_website_and_latest_report(data.website_id, current_user["id"])
    target_url = data.page_url.strip() or website["url"]

    if not is_safe_public_url(target_url):
        raise HTTPException(status_code=400, detail="Invalid or unsafe URL")

    fetched = fetch_page(target_url, timeout_seconds=15)
    html = fetched.get("html") or ""
    if not html:
        raise HTTPException(
            status_code=502,
            detail=fetched.get("error") or "Could not retrieve HTML for this page.",
        )

    return {
        "page_url": fetched.get("url") or target_url,
        "status_code": fetched.get("status_code"),
        "html": html[:240000],
    }


@router.post("/analyze-code")
def analyze_page_html(
    data: AnalyzeCodeRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    enforce_ai_feature_access(current_user, feature_key="ai_seo_optimization")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )
    db = get_database()

    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_analyze_code",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id, "page_url": data.page_url.strip() or website["url"]},
        ) as res:
            result = analyze_and_suggest_fixes(
                website_url=website["url"],
                source_code=data.source_code,
                page_url=data.page_url.strip() or website["url"],
                site_issues=report.get("issues", []),
            )
            if result["ai_used"]:
                res["usage"] = _usage(result)
            else:
                waive_charge(res, "No AI answer was used")
    except HTTPException:
        raise
    except Exception as error:
        raise _ai_error(db, "ai_analyze_code", error, website, current_user)

    log_system_event(
        "ai_request",
        f"HTML analysis completed for {website['url']}" + ("" if result["ai_used"] else " (fixed rules, no AI)"),
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={"operation": "ai_analyze_code", "website_id": data.website_id, "credits_deducted": res["cost"]},
        db=db,
    )

    return {
        "message": "SEO suggestions generated",
        "website_id": data.website_id,
        "website_url": website["url"],
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
        **result,
    }


@router.post("/apply-fixes")
def apply_page_fixes(
    data: ApplyFixesRequest,
    current_user: dict = Depends(get_current_user),
):
    enforce_ai_feature_access(current_user, feature_key="ai_seo_optimization")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )

    result = apply_selected_suggestions_and_validate(
        source_code=data.source_code,
        page_url=data.page_url.strip() or website["url"],
        accepted_suggestions=data.accepted_suggestions,
        site_issues=report.get("issues", []),
    )

    return {
        "message": "Selected fixes applied and re-validated",
        "website_id": data.website_id,
        **result,
    }


@router.post("/recommendations")
def get_recommendations(
    data: WebsiteAiRequest,
    current_user: dict = Depends(get_current_user),
    x_idempotency_key: str | None = Header(default=None),
):
    enforce_ai_feature_access(current_user, feature_key="ai_recommendations")
    website, report = _get_website_and_latest_report(
        data.website_id,
        current_user["id"],
    )

    issues = report.get("issues", [])
    if not issues:
        return {
            "message": "No SEO issues found",
            "website_id": data.website_id,
            "recommendations": [],
            "source": "gemini",
            "credits_deducted": 0,
            "credits_remaining": current_user["credits"]["remaining"],
        }

    db = get_database()
    try:
        with credit_protected_operation(
            db,
            current_user["id"],
            "ai_recommendations",
            source="web",
            idempotency_key=x_idempotency_key,
            metadata={"website_id": data.website_id, "website_url": website["url"]},
        ) as res:
            ai_result = generate_recommendations(website["url"], issues)

            if isinstance(ai_result, dict):
                if ai_result.get("error"):
                    raise RuntimeError(ai_result["error"])
                recommendations = ai_result.get("recommendations", [])
            elif isinstance(ai_result, list):
                recommendations = ai_result
            else:
                raise ValueError("Unexpected AI response format")

            if not isinstance(recommendations, list):
                raise ValueError("Recommendations must be a list")

    except HTTPException:
        raise
    except Exception as error:
        log_system_event(
            "api_error",
            f"AI recommendations failed for {website['url']}: {error}",
            user_id=current_user["id"],
            user_email=current_user.get("email"),
            severity="error",
            metadata={"operation": "ai_recommendations", "website_id": data.website_id},
            db=db,
        )
        raise HTTPException(
            status_code=502,
            detail=f"Could not generate AI recommendations: {str(error)}",
        )

    log_system_event(
        "ai_request",
        f"Generated {len(recommendations)} AI recommendations for {website['url']}",
        user_id=current_user["id"],
        user_email=current_user.get("email"),
        metadata={
            "operation": "ai_recommendations",
            "website_id": data.website_id,
            "credits_deducted": res["cost"],
            "count": len(recommendations),
        },
        db=db,
    )

    return {
        "message": "Recommendations generated successfully",
        "website_id": data.website_id,
        "recommendations": recommendations,
        "source": "gemini",
        "credits_deducted": res["cost"],
        "credits_remaining": res["credits_after"],
    }
