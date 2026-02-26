"""UIWeaver MCP — Configuration."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root or package directory
_env_path: Path = Path(__file__).parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)
else:
    load_dotenv()


class Config:
    """Reads required API keys from environment."""

    GEMINI_API_KEY: str = os.environ.get("GEMINI_API_KEY", "")

    @classmethod
    def validate(cls) -> None:
        """Raise if required config is missing."""
        cls.GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
        if not cls.GEMINI_API_KEY:
            raise RuntimeError(
                "GEMINI_API_KEY environment variable is not set. "
                "Get one from https://aistudio.google.com/apikey"
            )
