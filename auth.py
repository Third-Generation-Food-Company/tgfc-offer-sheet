"""Microsoft Graph API authentication via MSAL Client Credentials Flow.

Uses a client secret so the app authenticates itself — no user sign-in needed.
"""

import msal
import streamlit as st
from config import CLIENT_ID, TENANT_ID, CLIENT_SECRET, AUTHORITY, SCOPES


def get_access_token():
    """Get a valid access token using client credentials (app-only).

    Returns the access token string, or None if auth fails.
    No user interaction required.
    """
    if not CLIENT_SECRET:
        st.error(
            "**AZURE_CLIENT_SECRET** is not configured. "
            "Add it to your .env file or Streamlit Cloud secrets."
        )
        return None

    app = msal.ConfidentialClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        client_credential=CLIENT_SECRET,
    )

    result = app.acquire_token_for_client(scopes=SCOPES)

    if "access_token" in result:
        return result["access_token"]

    st.error(f"Auth failed: {result.get('error_description', 'Unknown error')}")
    return None
