"""
agentic_ai/config.py
────────────────────
Configuration for the Agentic AI Judicial Assistance System.
Coordinates endpoints for all 5 existing modules, LLM parameters,
and agent communication settings.
"""

import os
import sys
from pathlib import Path

# Resolve project directories
CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

from dotenv import load_dotenv

# All backend services share one repository-root environment file.
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

# LLM Configuration
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
if OPENAI_API_KEY:
    OPENAI_API_KEY = OPENAI_API_KEY.strip().strip('"').strip("'")

raw_model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
if raw_model in ("gpt-4-turbo", "gpt-4-turbo-preview", "gpt-4", "gpt-3.5-turbo"):
    # Upgrade deprecated legacy models to current active models
    OPENAI_MODEL = "gpt-4o-mini"
else:
    OPENAI_MODEL = raw_model
SERPAPI_KEY = os.getenv("SERPAPI_KEY", "")
IK_API_TOKEN = os.getenv("IK_API_TOKEN", os.getenv("INDIA_KANNON_API_KEY", ""))

# Microservice Endpoints (Existing 5 Modules + Evaluation)
MAIN_BACKEND_URL = os.getenv("MAIN_BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
RESEARCH_BACKEND_URL = os.getenv("RESEARCH_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/")
LEGAL_QA_URL = os.getenv("LEGAL_QA_URL", "http://127.0.0.1:8002").rstrip("/")
SUMMARY_URL = os.getenv("SUMMARY_URL", "http://127.0.0.1:8003").rstrip("/")
DOC_RETRIEVAL_URL = os.getenv("DOC_RETRIEVAL_URL", "http://127.0.0.1:8004").rstrip("/")
EVALUATION_URL = os.getenv("EVALUATION_URL", "http://127.0.0.1:8005").rstrip("/")

# Agent Server Configuration
AGENTIC_AI_PORT = int(os.getenv("AGENTIC_AI_PORT", "8006"))
AGENTIC_AI_HOST = os.getenv("AGENTIC_AI_HOST", "0.0.0.0")

# HTTP Client Timeout (seconds)
HTTP_TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "45"))
