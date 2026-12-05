"""Application configuration loaded from environment variables (.env)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # App settings
    APP_NAME: str = "DocChat AI"
    DEBUG: bool = True

    # Database (defaults to local SQLite; override with PostgreSQL URL in production)
    DATABASE_URL: str = "sqlite:///./docchat.db"

    # JWT authentication settings
    JWT_SECRET_KEY: str = "unsafe-dev-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Google Gemini API settings (used in Phase 4)
    GEMINI_API_KEY: str = ""
    GEMINI_CHAT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

    # Razorpay TEST mode settings (used in Phase 6)
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # Local storage directories
    CHROMA_PERSIST_DIR: str = "./chroma_db"
    UPLOAD_DIR: str = "./uploads"

    # Business rules
    FREE_STARTING_CREDITS: int = 5
    MAX_PDF_SIZE_MB: int = 10
    CHUNK_SIZE_WORDS: int = 500
    CHUNK_OVERLAP_WORDS: int = 50

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def sqlalchemy_database_url(self) -> str:
        """Normalize postgres:// URLs (used by some hosts) for SQLAlchemy 2.x."""
        if self.DATABASE_URL.startswith("postgres://"):
            return self.DATABASE_URL.replace("postgres://", "postgresql://", 1)
        return self.DATABASE_URL

    @property
    def max_pdf_size_bytes(self) -> int:
        return self.MAX_PDF_SIZE_MB * 1024 * 1024


# Credit packs available for purchase (prices stored in paise: Rs 49 = 4900 paise)
# Razorpay expects amounts in the smallest currency unit (paise for INR).
CREDIT_PACKS: dict[str, dict] = {
    "starter": {
        "name": "Starter Pack",
        "credits": 20,
        "amount_inr": 49,
        "amount_paise": 4900,
    },
    "pro": {
        "name": "Pro Pack",
        "credits": 60,
        "amount_inr": 129,
        "amount_paise": 12900,
    },
    "power": {
        "name": "Power Pack",
        "credits": 150,
        "amount_inr": 249,
        "amount_paise": 24900,
    },
}

settings = Settings()
