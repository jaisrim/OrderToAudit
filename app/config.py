import os
from decimal import Decimal
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _normalize_database_url(url: str) -> str:
    """Normalize postgres:// URLs from PaaS providers for SQLAlchemy 2.x."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-change-in-production")
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.environ.get(
            "DATABASE_URL",
            f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'order_to_audit.db')}",
        )
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True

    # Factory identity & GST settings
    FACTORY_NAME = os.environ.get(
        "FACTORY_NAME", "Sri Kaveri Traditional Snacks Pvt. Ltd."
    )
    FACTORY_GSTIN = os.environ.get("FACTORY_GSTIN", "33AABCS1429B1Z5")
    FACTORY_STATE = os.environ.get("FACTORY_STATE", "Tamil Nadu")
    FACTORY_STATE_CODE = os.environ.get("FACTORY_STATE_CODE", "33")
    FACTORY_ADDRESS = os.environ.get(
        "FACTORY_ADDRESS",
        "42, Industrial Estate, Thuvakudi, Tiruchirappalli, Tamil Nadu - 620015",
    )
    FACTORY_PHONE = os.environ.get("FACTORY_PHONE", "+91 431 2501234")
    VARIANCE_TOLERANCE_PCT = Decimal(
        os.environ.get("VARIANCE_TOLERANCE_PCT", "3.0")
    )


class DevelopmentConfig(Config):
    DEBUG = True


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
