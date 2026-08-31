"""Configuration module for LIDSS.

Handles environment variables, paths, and LLM provider configuration.
Designed to run out of the box in 'sample mode' if no API keys are supplied.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Base Directory of the Project
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env if present
load_dotenv(BASE_DIR / ".env")

# Project directories
DATA_DIR = BASE_DIR / "data"
DOCUMENTS_DIR = BASE_DIR / "documents"
UPLOADS_DIR = DOCUMENTS_DIR / "uploads"
CHROMA_PERSIST_DIR = BASE_DIR / os.getenv("CHROMA_PERSIST_DIR", "data/chroma_db")
SQLITE_DB_PATH = BASE_DIR / os.getenv("SQLITE_DB_PATH", "data/lidss_storage.db")

# Ensure required runtime directories exist
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Application Environment
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")

# LLM Provider Configuration
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL_NAME = os.getenv("OPENAI_MODEL_NAME", "gpt-4o-mini")
OPENAI_EMBEDDING_MODEL = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")

AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_DEPLOYMENT_NAME = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "")
AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-15-preview")

# Vector Database configuration
VECTOR_DB_TYPE = os.getenv("VECTOR_DB_TYPE", "chroma").lower()

# Verification threshold
CONFIDENCE_THRESHOLD = 0.80  # Values with confidence < 80% flagged for human review

def is_llm_configured() -> bool:
    """Check if a real LLM provider with valid API key is configured."""
    if LLM_PROVIDER == "openai" and OPENAI_API_KEY and not OPENAI_API_KEY.startswith("your_"):
        return True
    if LLM_PROVIDER == "azure_openai" and AZURE_OPENAI_API_KEY:
        return True
    return False
