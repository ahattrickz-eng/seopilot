# SEOPilot SaaS Platform Improvements — Documentation

## 1. Overview of Implemented Modules
- **Module 1 (Subscription & Pricing Management)**: Configurable Basic (Free: 2 websites, 2 reports, 0 AI credits), Professional (100 credits, 10 websites, full AI & WP Premium), and Business (500 credits, 50 websites, full AI & Advanced Reports) tiers.
- **Module 2 (Centralized Atomic Credit Management)**: Two-phase atomic credit reservation (`find_one_and_update` with `$gte` check), automatic refund on AI failure, negative balance prevention, `X-Idempotency-Key` duplicate deduction prevention, and full `credit_transactions` audit ledger.
- **Module 3 (Private Developer Dashboard)**: Backend role-based authorization (`user` vs `developer`), protected `/developer/dashboard` route and `/api/developer/*` APIs displaying live MongoDB metrics (Overview Analytics, User Management, Website Monitoring, Credit Monitoring, WordPress Monitoring, System Logs).
- **Module 4 & 5 (WordPress Plugin — `SEOPILOT – AI SEO ANALYZER`)**: Installable WordPress plugin supporting **Type A Free Users (Zero login, zero account, zero API key)** via rate-limited public APIs with downloadable HTML/CSV/JSON reports, plus **Type B Premium Users** authenticated via hashed API keys for Gemini AI Recommendations, AI SEO Optimization, AI Content Suggestions, and Credit History.
- **Module 6 & 7 (Backend API & MongoDB Integration)**: Unified authentication, extended `users` documents (backward-compatible backfill for existing users), and indexed MongoDB collections (`credit_transactions`, `api_keys`, `wordpress_connections`, `wordpress_usage`, `wordpress_free_reports`, `system_logs`).

---

## 2. Modified Existing Files

### Backend
| File | Summary of Changes |
|---|---|
| `backend/app/config/settings.py` | Added configurable plan limits (`PLAN_*`), initial credits, AI credit costs (`CREDIT_COST_*`), `DEVELOPER_EMAILS`, API key expiry, and WordPress rate/crawl limits. |
| `backend/app/database/mongodb.py` | Added MongoDB indexes for `users.role`, `users.subscription.plan`, `credit_transactions` (including unique partial index on `idempotency_key`), `api_keys`, `wordpress_connections`, `wordpress_usage`, `wordpress_free_reports`, and `system_logs`. |
| `backend/app/models/documents.py` | Extended `create_user_document` with default `role`, `status`, `subscription`, `credits`, and `last_login`. |
| `backend/app/authentication/dependencies.py` | Added `hydrate_user_context` (with legacy user backfill & suspended-account check) and `require_developer` RBAC guard. |
| `backend/app/routers/auth_routes.py` | Unified `get_current_user`, initialized SaaS user fields on register, tracked `last_login`, whitelisted developer role via `DEVELOPER_EMAILS`, and logged registration/login events. |
| `backend/app/routers/website_routes.py` | Enforced plan website limits (`enforce_website_limit`) and logged `website_registration`. |
| `backend/app/routers/crawler_routes.py` | Enforced plan report limits (`enforce_report_limit`), applied plan crawl page cap, and logged `seo_audit`. |
| `backend/app/routers/ai_routes.py` | Enforced backend AI subscription access (rejects Basic users), wrapped AI endpoints in atomic `credit_protected_operation`, returned `credits_deducted` & `credits_remaining`, and logged AI requests/errors. |
| `backend/app/services/crawl_job_manager.py` | Logged completed/stopped/failed background crawls to `system_logs`. |
| `backend/app/main.py` | Registered 5 new SaaS/WordPress routers and added HTTP 5xx error logging middleware. |

### Frontend
| File | Summary of Changes |
|---|---|
| `frontend/src/context/AuthContext.jsx` | Added `refreshUser()`, `isDeveloper`, `subscription`, and `credits` context properties. |
| `frontend/src/App.jsx` | Added `/billing`, `/api-keys`, and `DeveloperRoute`-protected `/developer/dashboard`. |
| `frontend/src/components/Sidebar.jsx` | Added Subscription & Credits, API Keys & WordPress links, live plan/credit footer, and Developer Dashboard link (visible only to `role === "developer"`). |
| `frontend/src/components/Navbar.jsx` | Added live plan & remaining credits badge and route titles for new pages. |
| `frontend/src/pages/Dashboard.jsx` | Added Remaining AI Credits & Active Plan strip with links to Billing & API Keys. |
| `frontend/src/pages/Websites.jsx` | Added plan website quota badge and Upgrade Plan link. |
| `frontend/src/pages/Recommendations.jsx` | Added Basic plan upgrade notice, remaining credits indicator, and post-AI credit refresh. |
| `frontend/src/pages/AiSolver.jsx` | Added Basic plan upgrade notice, remaining credits indicator, and post-AI credit refresh. |
| `frontend/src/components/landing/Pricing.jsx` | Aligned landing pricing tiers with Basic (Free), Professional (100 credits), and Business (500 credits). |

---

## 3. Newly Created Files

### Backend
- `backend/app/services/activity_log_service.py` — System audit log service (`system_logs`).
- `backend/app/services/subscription_service.py` — Plan catalog, expiration checks, quota enforcement, and upgrades.
- `backend/app/services/credit_service.py` — Atomic credit reservation, commit, refund, idempotency, balance & history queries.
- `backend/app/services/api_key_service.py` — Secure API key generation, SHA-256 hashing, revocation, rotation, expiration, domain binding, and WordPress API key authentication.
- `backend/app/services/rate_limiter.py` — Sliding-window rate limiter for public and API-key endpoints.
- `backend/app/services/wordpress_ai_service.py` — Gemini-powered WordPress AI Recommendations, AI SEO Optimization, and AI Content Suggestions.
- `backend/app/routers/subscription_routes.py` — `/api/subscription/plans`, `/current`, `/upgrade`.
- `backend/app/routers/credit_routes.py` — `/api/credits/balance`, `/history`.
- `backend/app/routers/api_key_routes.py` — `/api/api-keys/generate`, `GET /api/api-keys`, `/{key_id}/rotate`, `DELETE /{key_id}`.
- `backend/app/routers/developer_routes.py` — Role-protected `/api/developer/dashboard`, `/users`, `/websites`, `/credits`, `/ai-usage`, `/wordpress-connections`, `/logs`.
- `backend/app/routers/wordpress_routes.py` — Free public `/api/wordpress/free/*` and Premium API-key `/api/wordpress/*` endpoints.
- `backend/tests/test_saas_platform.py` — Integration, concurrency, security, WordPress, and regression test suite.

### Frontend
- `frontend/src/components/DeveloperRoute.jsx` — Developer-only route guard.
- `frontend/src/services/subscriptionService.js`
- `frontend/src/services/creditService.js`
- `frontend/src/services/apiKeyService.js`
- `frontend/src/services/developerService.js`
- `frontend/src/pages/Billing.jsx` — Subscription upgrade, remaining credits, and Credit Usage History page.
- `frontend/src/pages/ApiKeys.jsx` — API key management and connected WordPress sites page.
- `frontend/src/pages/DeveloperDashboard.jsx` — Private Developer Dashboard (`/developer/dashboard`).

### WordPress Plugin (`wordpress-plugin/seopilot-ai-seo-analyzer/`)
- `seopilot-ai-seo-analyzer.php` — Main WordPress plugin bootstrap & lifecycle hooks.
- `includes/class-seopilot-api.php` — Server-side FastAPI HTTPS client (Free + Premium API key).
- `includes/class-seopilot-admin.php` — 9-tab WordPress Admin sidebar interface & AJAX controller.
- `includes/class-seopilot-reports.php` — Downloadable HTML, CSV, and JSON SEO report exporter.
- `assets/css/seopilot-admin.css` — Responsive SEOPilot-branded admin styles.
- `assets/js/seopilot-admin.js` — Interactive WordPress admin frontend (never exposes API keys to JS).
- `readme.txt` — WordPress Plugin Directory readme.

---

## 4. Configuration & Setup Notes
1. **Developer Account**: Add your developer email(s) to `DEVELOPER_EMAILS` in `backend/.env` (default: `developer@seopilot.com`), then register or log in with that email to access `/developer/dashboard`.
2. **Configurable Limits & Credit Costs**: Override any `PLAN_*` or `CREDIT_COST_*` environment variable in `backend/.env`.
3. **Installing the WordPress Plugin**: Zip `wordpress-plugin/seopilot-ai-seo-analyzer/` and upload it in WordPress under *Plugins → Add New → Upload Plugin*, then activate. Free SEO analysis & reports work immediately with no login. To enable AI features, configure the backend API URL in *Settings* and enter a Professional/Business API key in *Account Connection*.
