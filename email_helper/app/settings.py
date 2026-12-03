"""Settings, read once from environment variables.

Nothing secret is ever written in code. On your computer the values come from a
`.env` file; on the hosting site (Render) you type them into its "Environment" page.
"""

import os
from dataclasses import dataclass

try:  # Optional: load a local .env file when python-dotenv is installed.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    agency_name: str
    signer_name: str
    booking_link: str
    max_ai_requests_per_ip: int

    @property
    def ai_enabled(self) -> bool:
        return bool(self.gemini_api_key)


def load_settings() -> Settings:
    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        # A model that is free on Google's free tier (checked December 2026).
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.5-flash").strip(),
        agency_name=os.getenv("AGENCY_NAME", "Maple & Pine Creative").strip(),
        signer_name=os.getenv("SIGNER_NAME", "Alex").strip(),
        booking_link=os.getenv("BOOKING_LINK", "https://cal.example.com/maple-pine/intro").strip(),
        # Protects the free AI quota on the public demo: new AI requests per visitor per hour.
        max_ai_requests_per_ip=int(os.getenv("MAX_AI_REQUESTS_PER_IP", "40")),
    )
