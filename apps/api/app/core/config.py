from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ProviderName = Literal["openai", "gemini", "groq", "anthropic", ""]
PI_DEV_ORIGIN = "http://localhost:3200"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    redis_url: SecretStr
    cors_origins: list[str] = ["http://localhost:3000"]
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "api"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    # Wait for a free pooled connection; separate from dependency (health) timeouts.
    db_pool_timeout_seconds: float = Field(default=10, gt=0, le=60)
    dependency_timeout_seconds: float = Field(default=3, gt=0, le=30)

    # Database hosting. Neon (serverless PostgreSQL) is the supported managed database:
    # DATABASE_URL may be Neon's pooled connection string as copied from the console
    # (postgresql://…-pooler…neon.tech/db?sslmode=require&channel_binding=require);
    # MIGRATION_DATABASE_URL should be the direct (unpooled) endpoint for Alembic.
    # SSL, pooler mode and prepared-statement handling are derived from the URL unless
    # set explicitly below.
    migration_database_url: SecretStr | None = None  # empty means "same as DATABASE_URL"
    database_ssl: Literal["disable", "prefer", "require", "verify-full"] | None = None
    database_ssl_root_cert: str | None = None  # CA bundle path for private certificates
    database_pooled: bool | None = None  # PgBouncer transaction pooling (Neon "-pooler")
    # Protocol-level prepared statements through the pooler. Neon's PgBouncer supports
    # them (measured: one round trip per cached query instead of two), so the default is
    # on for Neon and off for other PgBouncer deployments.
    database_pooler_prepared_statements: bool | None = None
    db_connect_timeout_seconds: float = Field(default=10, gt=0, le=60)  # Neon cold starts
    # "ipv4" skips IPv6 addresses for the database host: on networks without working IPv6
    # the driver otherwise waits on each unreachable AAAA address before trying IPv4.
    database_ip_family: Literal["auto", "ipv4"] = "auto"
    db_pool_recycle_seconds: int = Field(default=300, ge=30, le=3600)

    # Authentication and sessions
    session_cookie_name: str = "platform_session"
    csrf_cookie_name: str = "platform_csrf"
    session_ttl_hours: int = Field(default=168, ge=1, le=720)
    cookie_secure: bool | None = None  # defaults to True in production
    allow_registration: bool = True
    login_max_failures: int = Field(default=5, ge=3, le=20)
    login_lockout_minutes: int = Field(default=15, ge=1, le=1440)
    rate_limit_login_per_minute: int = Field(default=10, ge=1, le=1000)
    trusted_proxy_hops: int = Field(default=0, ge=0, le=3)
    # Self-service "forgot password": token lifetime, and rate limits for both steps.
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    rate_limit_password_reset_per_hour: int = Field(default=5, ge=1, le=100)
    # Email verification: sent at sign-up, resendable; nothing is gated on it yet.
    email_verification_ttl_minutes: int = Field(default=1440, ge=5, le=10080)
    rate_limit_email_verification_per_hour: int = Field(default=5, ge=1, le=100)
    # Member invites: how long an invited person has to set their first password.
    member_invite_ttl_minutes: int = Field(default=10080, ge=60, le=43200)
    # Canonical browser origin of the web app, used to build links sent in email (password
    # reset). Kept separate from cors_origins, which may list several allowed origins.
    web_public_url: str = "http://localhost:3000"

    @property
    def web_base(self) -> str:
        """The Owner OS address for links in emails. A server still on the development
        default uses its HTTPS browser origin (when it has one), never localhost."""
        url = self.web_public_url.rstrip("/")
        if "localhost" in url or "127.0.0.1" in url:
            live = next((o for o in self.cors_origins if o.startswith("https://")), None)
            if live:
                return live.rstrip("/")
        return url

    # Background jobs: 'inline' runs jobs in-process and is only for development/tests.
    job_queue_mode: Literal["arq", "inline"] = "arq"
    job_queue_name: str = "arq:queue"

    # Secrets at rest (Fernet key); required to store per-connection provider tokens.
    secrets_encryption_key: SecretStr | None = None

    # AI gateway. Provider order and model aliases are configuration, never code.
    primary_llm_provider: ProviderName = "openai"
    fallback_llm_provider: ProviderName = "gemini"
    secondary_fallback_llm_provider: ProviderName = "groq"
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    openai_models: dict[str, str] = {}
    gemini_models: dict[str, str] = {}
    groq_models: dict[str, str] = {}
    anthropic_models: dict[str, str] = {}
    openai_base_url: str = "https://api.openai.com/v1"
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    llm_timeout_seconds: float = Field(default=20, gt=0, le=120)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    semantic_search_enabled: bool = False
    embedding_dimensions: int = Field(default=1536, ge=2, le=4096)
    # Gateway resilience, defaults and budgets (see docs/AI_GATEWAY.md).
    # Registry defaults fill aliases missing from *_models. None = on, except app_env=test
    # (so test settings that inherit real keys never reach providers via default models).
    ai_use_default_models: bool | None = None
    groq_structured_output: Literal["json_schema", "json_object"] = "json_object"
    llm_circuit_failure_threshold: int = Field(default=3, ge=1, le=100)
    llm_circuit_cooldown_seconds: float = Field(default=30, gt=0, le=3600)
    # A rejected key or finished credits/quota pauses that provider this long (requests go
    # to the next provider meanwhile). Saving a new key for it ends the pause at once.
    llm_circuit_quota_cooldown_seconds: float = Field(default=600, gt=0, le=86400)
    # After the three-slot order, also try any other provider that has a key.
    ai_failover_all_configured: bool = True
    llm_retry_after_max_seconds: float = Field(default=2, ge=0, le=30)
    # "provider:model" -> {"input": USD per 1M tokens, "output": USD per 1M tokens}
    ai_model_prices: dict[str, dict[str, Decimal]] = {}
    ai_tenant_daily_token_limit: int | None = Field(default=None, ge=1)
    ai_tenant_daily_cost_limit: Decimal | None = Field(default=None, gt=0)
    # Alerts (never a block): a workspace with more than this many OpenAI calls in 24 hours, or
    # whose estimated cost passes the cost line, is told once a day (see ai/spend_watch.py). The
    # cost line only counts models with a known price (`ai_model_prices`), so the call line is
    # the one that always works. None turns a line off.
    ai_daily_openai_call_alert: int | None = Field(default=1500, ge=1)
    ai_daily_cost_alert: Decimal | None = Field(default=None, gt=0)

    # WhatsApp Cloud API (platform-level app credentials; per-number tokens are encrypted).
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    whatsapp_graph_base_url: str = "https://graph.facebook.com"
    whatsapp_graph_version: str = "v21.0"
    # Workzap Connect (NORI): pi's one Workzap number asks NORI first. See pi_saas/nori_bridge.py.
    nori_bridge_url: str = ""  # e.g. https://nori.workzap.ai/api/workzap/inbound
    nori_bridge_secret: SecretStr | None = None
    nori_bridge_phone_number_id: str = ""  # the Workzap number's Kapso/Meta phone number id
    # nori credits bridge (pi_saas/nori_credits): inert unless BOTH are set and a workspace turns on
    # response_rules.nori_bridge.enabled. NORI_BASE_URL is nori's origin (https://host); the secret
    # signs both directions (X-Workzap-Signature). NORI_BRIDGE_KILL=true answers the send door 503
    # and makes the inbound hook pass every message straight on, with no redeploy of settings.
    nori_base_url: str = ""
    workzap_bridge_secret: SecretStr | None = None
    nori_bridge_kill: bool = False
    media_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    knowledge_upload_max_bytes: int = Field(default=1024 * 1024, ge=1024, le=10 * 1024 * 1024)

    # --- Integrations (owned by app/integrations; documented in docs/INTEGRATIONS.md) ---
    # When true, production startup requires SECRETS_ENCRYPTION_KEY (credentials fail closed).
    integrations_enabled: bool = True
    # Older Fernet keys that may still decrypt stored credentials (comma-separated).
    # SECRETS_ENCRYPTION_KEY may itself be "new,old"; the first key always encrypts.
    secrets_encryption_previous_keys: SecretStr | None = None
    # Public HTTPS origin of the API as providers reach it (inbound webhook URLs).
    integrations_public_base_url: str | None = None
    # Meeting bot provider (Recall.ai): pi joins a Zoom/Meet/Teams call. Empty key = feature
    # unavailable. The webhook secret ("whsec_...") signs the provider's callbacks; without it the
    # callback route refuses everything. Region = the Recall region the key was created in.
    # Search keys for pi's autonomous research: Tavily first (TAVILY_API_KEY, 1,000 free credits a
    # month), Brave as the fallback (BRAVE_SEARCH_API_KEY). With neither set, the
    # brain.web_research setting does nothing.
    tavily_api_key: SecretStr | None = None
    brave_search_api_key: SecretStr | None = None
    recall_api_key: SecretStr | None = None
    recall_webhook_secret: SecretStr | None = None
    recall_region: Literal["us-west-2", "us-east-1", "eu-central-1", "ap-northeast-1"] = "us-west-2"
    # pi's own video rooms (Stream Video). Empty key or secret = rooms unavailable. The secret also
    # signs the provider's callbacks and the room tokens; keep it only on the server.
    stream_api_key: str | None = None
    stream_api_secret: SecretStr | None = None
    # Exact OAuth redirect URI registered with providers; callback path is fixed.
    oauth_redirect_base_url: str | None = None
    oauth_state_ttl_seconds: int = Field(default=600, ge=60, le=3600)
    # Outbound HTTP (all provider/webhook calls go through app.integrations.http).
    outbound_connect_timeout_seconds: float = Field(default=5, gt=0, le=30)
    outbound_read_timeout_seconds: float = Field(default=15, gt=0, le=120)
    outbound_total_timeout_seconds: float = Field(default=30, gt=0, le=300)
    outbound_max_response_bytes: int = Field(default=2 * 1024 * 1024, ge=1024, le=50 * 1024**2)
    outbound_verify_tls: bool = True
    # Hosts allowed over plain http (development/test only; rejected in production).
    outbound_http_allowlist: list[str] = []
    # Extra destination ports allowed besides 443 (and 80 for allowlisted http hosts).
    outbound_allowed_ports: list[int] = []
    # Inbound webhooks
    webhook_max_body_bytes: int = Field(default=1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    webhook_replay_window_seconds: int = Field(default=300, ge=30, le=3600)
    webhook_payload_retention_days: int = Field(default=30, ge=1, le=365)
    webhook_stored_payload_max_bytes: int = Field(default=64 * 1024, ge=1024, le=1024 * 1024)
    # Outbound deliveries / outbox
    delivery_max_attempts: int = Field(default=8, ge=1, le=20)
    delivery_backoff_base_seconds: float = Field(default=30, gt=0, le=3600)
    delivery_backoff_max_seconds: float = Field(default=6 * 3600, gt=0, le=86400)
    outbox_batch_size: int = Field(default=100, ge=1, le=1000)
    # Circuit breaker and provider rate limits
    circuit_failure_threshold: int = Field(default=5, ge=1, le=100)
    circuit_cooldown_seconds: int = Field(default=60, ge=5, le=3600)
    integration_rate_limit_per_minute: int = Field(default=120, ge=1, le=100000)
    integration_rate_limit_fallback_per_minute: int = Field(default=20, ge=1, le=10000)
    # Platform-level email (used when a workspace has no connected email integration)
    platform_smtp_host: str | None = None
    platform_smtp_port: int = Field(default=587, ge=1, le=65535)
    platform_smtp_username: str | None = None
    platform_smtp_password: SecretStr | None = None
    platform_smtp_from: str | None = None
    platform_smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    platform_smtp_timeout_seconds: float = Field(default=10, gt=0, le=60)
    # Object storage defaults
    storage_default_region: str = "us-east-1"
    storage_signed_url_ttl_seconds: int = Field(default=900, ge=60, le=7 * 86400)
    storage_max_upload_bytes: int = Field(default=25 * 1024 * 1024, ge=1024, le=5 * 1024**3)
    # Stripe API base (override only for tests/mocks)
    stripe_api_base_url: str = "https://api.stripe.com"
    # Google Calendar: the platform's OAuth web client (each business still authorizes
    # its own calendar). Base URL override only for tests/mocks.
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None
    google_calendar_api_base_url: str = "https://www.googleapis.com/calendar/v3"
    # Shopify: the platform's Shopify app (Dev Dashboard). Each store owner authorizes it.
    shopify_client_id: str | None = None
    shopify_client_secret: SecretStr | None = None
    shopify_api_version: str = Field(default="2026-07", pattern=r"^\d{4}-\d{2}$")
    api_key_max_per_environment: int = Field(default=50, ge=1, le=1000)

    # --- Standalone Pi WhatsApp app (see docs/PI_SAAS.md) ---
    # Browser origins of the separate Pi frontend. Pi sessions use their own cookies and
    # are accepted only on /api/v1/pi-app routes; Owner OS sessions never reach them.
    pi_app_origins: list[str] = [PI_DEV_ORIGIN]
    pi_app_public_url: str = PI_DEV_ORIGIN
    pi_session_cookie_name: str = "pi_session"
    pi_csrf_cookie_name: str = "pi_csrf"
    pi_allow_registration: bool = True
    # Live inbox updates (Server-Sent Events, docs/pi-saas/live-events.md). Off by default: with it
    # off nothing is published, the stream answers "disabled" and every screen keeps polling.
    pi_events_enabled: bool = False
    pi_trial_plan: str = "starter"
    pi_past_due_grace_days: int = Field(default=7, ge=0, le=60)
    # A business connects WhatsApp only after the operator approved its verification and
    # it paid (or was given a free plan). Owner OS workspaces are never gated.
    pi_whatsapp_requires_approval: bool = True
    pi_number_hold_days: int = Field(default=7, ge=1, le=30)
    # Kapso (WhatsApp onboarding provider). One server-held project key operates the
    # connections each business authorizes; it is never a customer's Meta token.
    kapso_api_key: SecretStr | None = None
    kapso_webhook_secret: SecretStr | None = None
    kapso_base_url: str = "https://api.kapso.ai"
    kapso_meta_api_version: str = "v24.0"
    kapso_setup_countries: list[str] = []  # ISO codes offered for new-number requests
    # Who pays Meta's message fees on numbers set up through Kapso: "partner_managed" is
    # billed to the platform's Kapso credits (and recovered through Pi plans);
    # "customer_managed" means each business pays Meta directly.
    kapso_meta_billing_mode: Literal["partner_managed", "customer_managed"] = "partner_managed"
    # Kapso customer that holds the platform's shared number pool.
    kapso_pool_customer_name: str = "Pi number pool"
    # Platform billing for Pi subscriptions (separate from any business's own Stripe).
    pi_billing_stripe_secret_key: SecretStr | None = None
    pi_billing_stripe_webhook_secret: SecretStr | None = None
    # Stripe Tax requires registrations set up in the user's own Stripe Dashboard first;
    # keep checkout behavior unchanged (no tax fields sent) until this is explicitly on.
    pi_billing_stripe_tax_enabled: bool = False

    @property
    def secure_cookies(self) -> bool:
        return self.app_env == "production" if self.cookie_secure is None else self.cookie_secure

    def provider_order(self) -> list[str]:
        order: list[str] = []
        for name in (
            self.primary_llm_provider,
            self.fallback_llm_provider,
            self.secondary_fallback_llm_provider,
        ):
            if name and name not in order:
                order.append(name)
        return order

    @model_validator(mode="after")
    def validate_connections(self) -> "Settings":
        from app.core.database import resolve_database

        try:
            databases = [
                resolve_database(self, url.get_secret_value())
                for url in (self.database_url, self.migration_database_url)
                if url is not None and url.get_secret_value()
            ]
            cache = make_url(self.redis_url.get_secret_value())
        except Exception:
            raise ValueError("Invalid connection configuration") from None
        if cache.drivername not in {"redis", "rediss"}:
            raise ValueError("Use PostgreSQL and Redis connection URLs")
        if not self.allowed_hosts or "*" in self.allowed_hosts:
            raise ValueError("Explicit allowed hosts are required")
        if any(
            not origin.startswith(("http://", "https://"))
            for origin in [*self.cors_origins, *self.pi_app_origins, self.web_public_url]
        ):
            raise ValueError("Explicit HTTP origins are required")
        if self.app_env == "production":
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("Production browser origins require HTTPS")
            if self.job_queue_mode != "arq":
                raise ValueError("Production requires the ARQ job queue")
            if self.cookie_secure is False:
                raise ValueError("Production requires secure cookies")
            if any(db.remote and db.ssl_mode in (None, "disable", "prefer") for db in databases):
                raise ValueError("Production requires SSL for remote databases")
            # Integrations: fail closed on credential storage and plaintext egress.
            if self.integrations_enabled and not self.secrets_encryption_key:
                raise ValueError("Production integrations require SECRETS_ENCRYPTION_KEY")
            if self.outbound_http_allowlist:
                raise ValueError("Plain-http outbound allowlist is not allowed in production")
            if not self.outbound_verify_tls:
                raise ValueError("Production requires outbound TLS verification")
            for base in (self.integrations_public_base_url, self.oauth_redirect_base_url):
                if base and not base.startswith("https://"):
                    raise ValueError("Production integration URLs require HTTPS")
            # An unconfigured Pi app stays disabled in production (no allowed origins,
            # no public URL) instead of failing existing Owner OS deployments.
            if self.pi_app_origins == [PI_DEV_ORIGIN]:
                self.pi_app_origins = []
            if self.pi_app_public_url == PI_DEV_ORIGIN:
                self.pi_app_public_url = ""
            if any(not origin.startswith("https://") for origin in self.pi_app_origins):
                raise ValueError("Production Pi app origins require HTTPS")
            if self.pi_app_public_url and not self.pi_app_public_url.startswith("https://"):
                raise ValueError("Production Pi app URL requires HTTPS")
            if self.pi_session_cookie_name == self.session_cookie_name:
                raise ValueError("Pi and Owner OS sessions need distinct cookie names")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
