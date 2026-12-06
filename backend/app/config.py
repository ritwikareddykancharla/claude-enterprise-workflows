"""Runtime configuration for Claude Enterprise Knowledge & Workflow Studio."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    app_name: str = "Claude Enterprise Knowledge & Workflow Studio"
    version: str = "2.0.0"
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{Path(__file__).resolve().parents[2] / 'workflow_studio.db'}",
    )
    jwt_secret: str = os.getenv("JWT_SECRET", "claude-enterprise-workflows-dev-secret-2026")
    jwt_ttl_seconds: int = int(os.getenv("JWT_TTL_SECONDS", "86400"))
    provider: str = os.getenv("PROVIDER", os.getenv("DEFAULT_PROVIDER", "bedrock"))
    default_provider: str = os.getenv("PROVIDER", os.getenv("DEFAULT_PROVIDER", "bedrock"))
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-haiku-4-5-20251001")
    anthropic_sonnet_model: str = os.getenv("ANTHROPIC_SONNET_MODEL", "claude-sonnet-4-6")
    anthropic_fast_model: str = os.getenv("ANTHROPIC_FAST_MODEL", "claude-haiku-4-5-20251001")
    aws_region: str = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-west-2"))
    bedrock_model: str = os.getenv(
        "BEDROCK_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    )
    bedrock_sonnet_model: str = os.getenv(
        "BEDROCK_SONNET_MODEL", "us.anthropic.claude-sonnet-4-6"
    )
    bedrock_fast_model: str = os.getenv(
        "BEDROCK_FAST_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    )
    use_live_bedrock: bool = os.getenv("USE_LIVE_BEDROCK", "0").lower() in ("1", "true", "yes")
    enable_prompt_caching: bool = os.getenv("ENABLE_PROMPT_CACHING", "true").lower() in (
        "1",
        "true",
        "yes",
    )
    benchmark_results_path: Path = Path(
        os.getenv(
            "BENCHMARK_RESULTS_PATH",
            str(Path(__file__).resolve().parents[2] / "benchmarks" / "results.json"),
        )
    )


def require_auth_enabled() -> bool:
    """Dynamically check REQUIRE_AUTH env var so tests and deployments can enforce JWT auth."""
    return os.getenv("REQUIRE_AUTH", "0").lower() in ("1", "true", "yes")


def active_provider_name() -> str:
    """Return the active default provider configured via PROVIDER env var."""
    return os.getenv("PROVIDER", settings.provider).lower().strip() or "bedrock"


settings = Settings()
