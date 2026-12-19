from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"
    
    def validate_api_key(self):
        """Validate that API key is set before making requests."""
        if not self.openai_api_key:
            raise ValueError(
                "OPENAI_API_KEY is not set. Please:\n"
                "1. Create a .env file in the repository root\n"
                "2. Add: OPENAI_API_KEY=your_api_key_here\n"
                "3. Get your API key from: https://platform.openai.com/api-keys"
            )

settings = Settings()
