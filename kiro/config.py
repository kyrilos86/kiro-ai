"""Central configuration, read from environment variables (see .env.example)."""
import os
import secrets
import logging
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("kiro")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self) -> None:
        self.env = os.getenv("KIRO_ENV", "development")
        self.database_url = os.getenv("DATABASE_URL", "sqlite:///./kiro.db")
        # Render/Heroku style URLs use the postgres:// scheme; SQLAlchemy needs postgresql://
        if self.database_url.startswith("postgres://"):
            self.database_url = self.database_url.replace("postgres://", "postgresql://", 1)

        self.secret_key = os.getenv("SECRET_KEY", "")
        if not self.secret_key:
            if self.env == "production":
                raise RuntimeError("SECRET_KEY must be set when KIRO_ENV=production")
            self.secret_key = secrets.token_urlsafe(32)
            log.warning("SECRET_KEY not set: using an ephemeral key (sessions reset on restart).")
        elif len(self.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be at least 32 characters (try: python -c \"import secrets;print(secrets.token_urlsafe(48))\")")
        self.token_ttl_minutes = int(os.getenv("TOKEN_TTL_MINUTES", "720"))
        self.cookie_secure = _bool("COOKIE_SECURE", self.env == "production")

        # Anthropic
        self.anthropic_api_key = os.getenv("ANTHROPIC_API_KEY", "")
        self.anthropic_model = os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5")
        self.anthropic_url = os.getenv("ANTHROPIC_URL", "https://api.anthropic.com/v1/messages")
        self.max_tokens = int(os.getenv("MAX_TOKENS", "900"))

        # Cost / abuse protection for a public demo
        self.daily_llm_cap = int(os.getenv("DAILY_LLM_CAP", "100"))        # real Claude calls per UTC day
        self.chat_rate_per_minute = int(os.getenv("CHAT_RATE_PER_MINUTE", "10"))  # per user
        self.login_rate_per_minute = int(os.getenv("LOGIN_RATE_PER_MINUTE", "10"))  # per IP

        # Accounts
        self.allow_signup = _bool("ALLOW_SIGNUP", False)
        self.enable_demo = _bool("ENABLE_DEMO", False)
        self.admin_email = os.getenv("ADMIN_EMAIL", "").strip().lower()
        self.admin_password = os.getenv("ADMIN_PASSWORD", "")

        # Slack
        self.slack_signing_secret = os.getenv("SLACK_SIGNING_SECRET", "")
        self.slack_bot_token = os.getenv("SLACK_BOT_TOKEN", "")
        self.slack_api_url = os.getenv("SLACK_API_URL", "https://slack.com/api")

    @property
    def llm_configured(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def slack_configured(self) -> bool:
        return bool(self.slack_signing_secret and self.slack_bot_token)


settings = Settings()
