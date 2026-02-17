"""Configuration loaded from .env (local) or Streamlit secrets (cloud)."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")


def _get(key, default=""):
    """Try env vars first, then st.secrets as fallback for cloud deployment."""
    val = os.getenv(key)
    if val:
        return val
    try:
        import streamlit as st
        return st.secrets[key]
    except Exception:
        return default


CLIENT_ID = _get("AZURE_CLIENT_ID")
TENANT_ID = _get("AZURE_TENANT_ID")
SHAREPOINT_FILE_URL = _get("SHAREPOINT_FILE_URL")
DROPBOX_TOKEN = _get("DROPBOX_TOKEN")

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPES = ["Files.Read.All", "Sites.Read.All", "User.Read", "Mail.ReadWrite"]

TOKEN_CACHE_FILE = Path(__file__).parent / "token_cache.bin"
