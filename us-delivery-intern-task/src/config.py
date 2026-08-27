"""
Central configuration. All tunables come from environment variables (see .env.example)
so nothing sensitive or environment-specific is hard-coded in source.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # no-op in prod if .env is absent; picks up local .env for dev

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str | None = os.getenv("GEMINI_API_KEY")
    model: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
    temperature: float = float(os.getenv("GEMINI_TEMPERATURE", "0"))
    max_tokens: int = int(os.getenv("GEMINI_MAX_TOKENS", "1500"))

    tickets_path: Path = PROJECT_ROOT / os.getenv("TICKETS_PATH", "data/tickets.json")
    accounts_path: Path = PROJECT_ROOT / os.getenv("ACCOUNTS_PATH", "data/accounts.json")
    kb_root: Path = PROJECT_ROOT / os.getenv("KB_ROOT", "knowledge-base")

    def require_api_key(self) -> str:
        if not self.gemini_api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Copy .env.example to .env and add your key, "
                "or export it in your shell before running."
            )
        return self.gemini_api_key


settings = Settings()