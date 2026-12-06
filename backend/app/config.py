"""Runtime configuration for Claude Enterprise Knowledge & Workflow Studio."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    app_name: str = "Claude Enterprise Knowledge & Workflow Studio"
    version: str = "1.0.0"
    database_url: str = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{Path(__file__).resolve().parents[2] / 'workflow_studio.db'}",
    )
    jwt_secret: str = os.getenv("JWT_SECRET", "claude-enterprise-workflows-dev-secret-2026")
    jwt_ttl_seconds: int = int(os.getenv("JWT_TTL_SECONDS", "86400"))
    default_provider: str = os.getenv("DEFAULT_PROVIDER", "anthropic")
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5")
    anthropic_fast_model: str = os.getenv("ANTHROPIC_FAST_MODEL", "claude-haiku-4-5")
    aws_region: str = os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "us-west-2"))
    bedrock_model: str = os.getenv(
        "BEDROCK_MODEL", "anthropic.claude-3-5-sonnet-20241022-v2:0"
    )
    bedrock_fast_model: str = os.getenv("BEDROCK_FAST_MODEL", "us.amazon.nova-lite-v1:0")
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


settings = Settings()
