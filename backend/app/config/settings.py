"""Application configuration settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    APP_NAME: str = "AI SEO Automation Platform"
    ENVIRONMENT: str = "development"

    API_PREFIX: str = "/api"
    FRONTEND_ORIGIN: str = "http://localhost:5173"

    # MySQL 8, e.g. mysql+pymysql://user:password@127.0.0.1:3306/seopilot?charset=utf8mb4
    DATABASE_URL: str = ""

    JWT_SECRET_KEY: str = "change-this-secret-key"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Local Ollama AI, used only when it is chosen as the default AI provider
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"
    OLLAMA_TIMEOUT_SECONDS: int = 120

    # AI providers. Every key below can also be set from Admin -> Platform Settings,
    # which overrides .env without a restart (see app/config/runtime_settings.py).
    AI_DEFAULT_PROVIDER: str = "claude"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-opus-5-5"
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    # Google Gemini (legacy). Never hardcode a key here: use .env or the admin panel.
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    # Razorpay payments
    RAZORPAY_MODE: str = "test"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""
    CURRENCY: str = "USD"
    PAYMENT_REMINDERS: bool = True

    # Company details printed on GST invoices
    COMPANY_NAME: str = ""
    COMPANY_GSTIN: str = ""
    COMPANY_ADDRESS: str = ""
    COMPANY_STATE: str = ""
    COMPANY_EMAIL: str = ""
    COMPANY_PHONE: str = ""
    INVOICE_PREFIX: str = "INV"
    GST_RATE_PERCENT: float = 18.0
    INVOICE_SAC: str = "997331"
    COMPANY_LUT: str = ""

    # Crawler configuration (0 = truly unlimited: crawl all reachable internal pages)
    CRAWL_TIMEOUT_SECONDS: int = 20
    MAX_CRAWL_PAGES: int = 0
    MAX_CRAWL_SAFETY_LIMIT: int = 0
    MAX_CRAWL_DEPTH: int = 20
    MAX_CRAWL_DURATION_SECONDS: int = 0
    CRAWL_CONCURRENCY: int = 5
    CRAWL_DELAY_SECONDS: float = 0.2
    RESPECT_ROBOTS_TXT: bool = True

    # Configurable SEO recommendation thresholds
    TITLE_MIN_LENGTH: int = 15
    TITLE_MAX_LENGTH: int = 65
    META_DESC_MIN_LENGTH: int = 50
    META_DESC_MAX_LENGTH: int = 160
    LOW_WORD_COUNT_THRESHOLD: int = 100

    # Google truncates titles/descriptions by pixel width, not characters
    # (desktop: title in ~20px Arial, description in ~14px Arial)
    TITLE_MIN_PIXELS: int = 160
    TITLE_MAX_PIXELS: int = 600
    META_DESC_MIN_PIXELS: int = 380
    META_DESC_MAX_PIXELS: int = 920
    MAX_IMAGE_SIZE_KB: int = 500
    MAX_ASSET_VERIFY_IMAGES: int = 80
    MAX_ASSET_VERIFY_EXTERNAL_LINKS: int = 60

    USER_AGENT: str = "SEOAutomationBot/1.0"

    # Folder where every finished audit is saved (relative paths start in the backend folder)
    AUDIT_REPORTS_DIR: str = "audit_reports"

    # Insights Studio: let MySQL data sources reach private addresses (localhost, office network).
    # Keep this off on a public server: customers could then reach the server's own databases.
    ANALYTICS_ALLOW_PRIVATE_DATABASES: bool = False

    # "Sign in with Google" for data sources (Google Cloud > APIs & Services > Credentials > Web application)
    GOOGLE_OAUTH_CLIENT_ID: str = ""
    GOOGLE_OAUTH_CLIENT_SECRET: str = ""

    WORDPRESS_USERNAME: str = ""
    WORDPRESS_APPLICATION_PASSWORD: str = ""

    # Optional external SEO provider credentials (real metrics only when configured; never fabricated)
    GOOGLE_PAGESPEED_API_KEY: str = ""
    OPENPAGERANK_API_KEY: str = ""
    DATAFORSEO_LOGIN: str = ""
    DATAFORSEO_PASSWORD: str = ""
    MOZ_ACCESS_ID: str = ""
    MOZ_SECRET_KEY: str = ""
    GOOGLE_PLACES_API_KEY: str = ""

    # SaaS Subscription Plan Limits (0 = unlimited)
    PLAN_BASIC_MAX_WEBSITES: int = 2
    PLAN_BASIC_MAX_REPORTS: int = 2
    PLAN_BASIC_INITIAL_CREDITS: int = 0
    PLAN_BASIC_MAX_CRAWL_PAGES: int = 25

    PLAN_PRO_MAX_WEBSITES: int = 10
    PLAN_PRO_MAX_REPORTS: int = 0
    PLAN_PRO_INITIAL_CREDITS: int = 100
    PLAN_PRO_MAX_CRAWL_PAGES: int = 250
    PLAN_PRO_PRICE_MONTHLY: int = 29
    PLAN_PRO_PRICE_ANNUAL: int = 24

    PLAN_BUSINESS_MAX_WEBSITES: int = 50
    PLAN_BUSINESS_MAX_REPORTS: int = 0
    PLAN_BUSINESS_INITIAL_CREDITS: int = 500
    PLAN_BUSINESS_MAX_CRAWL_PAGES: int = 0
    PLAN_BUSINESS_PRICE_MONTHLY: int = 79
    PLAN_BUSINESS_PRICE_ANNUAL: int = 64

    # Configurable AI Operation Credit Costs
    CREDIT_COST_AI_RECOMMENDATIONS: int = 5
    CREDIT_COST_AI_SOLVE: int = 10
    CREDIT_COST_AI_ASK: int = 2
    CREDIT_COST_AI_FIX_CODE: int = 8
    CREDIT_COST_AI_ANALYZE_CODE: int = 5
    CREDIT_COST_WP_AI_RECOMMENDATIONS: int = 5
    CREDIT_COST_WP_AI_OPTIMIZATION: int = 8
    CREDIT_COST_WP_AI_CONTENT: int = 6

    # Role-Based Access Control
    # The super admin is created ONLY via: python -m scripts.create_super_admin
    # (registering with any email never grants admin access)

    # Email OTP verification on registration
    EMAIL_VERIFICATION_REQUIRED: bool = True
    OTP_LENGTH: int = 6
    OTP_EXPIRY_MINUTES: int = 10
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 60

    # SMTP (leave SMTP_HOST empty in development: the OTP is printed to the backend console)
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = ""
    SMTP_FROM_NAME: str = "SEO Pilot"
    SMTP_USE_TLS: bool = True

    # API Key & WordPress Security Configuration
    API_KEY_DEFAULT_EXPIRY_DAYS: int = 365
    API_KEY_MAX_ACTIVE_PER_USER: int = 10
    WP_FREE_MAX_CRAWL_PAGES: int = 5
    WP_FREE_RATE_LIMIT_PER_HOUR: int = 10
    WP_FREE_RATE_LIMIT_BURST_PER_MIN: int = 3
    WP_PREMIUM_RATE_LIMIT_PER_MIN: int = 60
    WP_REQUIRE_HTTPS_IN_PRODUCTION: bool = True

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )


from app.config.runtime_settings import RuntimeSettings  # noqa: E402

# Values saved in Admin -> Platform Settings override .env at runtime.
settings = RuntimeSettings(Settings())
