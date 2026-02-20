"""Configuration loaded from .env (local) or Streamlit secrets (cloud)."""

import os
from pathlib import Path
from dotenv import load_dotenv

_env_path = Path(__file__).parent / ".env"
if _env_path.exists():
    load_dotenv(_env_path)


def _get(key, default=""):
    """Try st.secrets first (cloud), then env vars (local)."""
    try:
        import streamlit as st
        val = st.secrets[key]
        if val:
            return str(val).strip()
    except (KeyError, AttributeError, FileNotFoundError):
        pass
    except Exception:
        pass
    val = os.getenv(key)
    if val:
        return val
    return default


CLIENT_ID = _get("AZURE_CLIENT_ID")
TENANT_ID = _get("AZURE_TENANT_ID")
CLIENT_SECRET = _get("AZURE_CLIENT_SECRET")
SHAREPOINT_FILE_URL = _get("SHAREPOINT_FILE_URL")
DROPBOX_TOKEN = _get("DROPBOX_TOKEN")
DROPBOX_APP_KEY = _get("DROPBOX_APP_KEY")
DROPBOX_APP_SECRET = _get("DROPBOX_APP_SECRET")
DROPBOX_REFRESH_TOKEN = _get("DROPBOX_REFRESH_TOKEN")

AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPES = ["https://graph.microsoft.com/.default"]
