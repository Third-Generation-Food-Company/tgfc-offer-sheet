"""Microsoft Graph API authentication via MSAL Device Code Flow."""

import msal
import streamlit as st
from config import CLIENT_ID, TENANT_ID, AUTHORITY, SCOPES, TOKEN_CACHE_FILE


def _build_cache():
    """Load or create a persistent token cache."""
    cache = msal.SerializableTokenCache()
    if TOKEN_CACHE_FILE.exists():
        cache.deserialize(TOKEN_CACHE_FILE.read_text())
    return cache


def _save_cache(cache):
    """Persist cache to disk if it changed."""
    if cache.has_state_changed:
        TOKEN_CACHE_FILE.write_text(cache.serialize())


def get_access_token():
    """Get a valid access token, using cached token or device code flow.

    Returns the access token string, or None if auth fails.
    Displays device code instructions in the Streamlit sidebar when needed.
    """
    cache = _build_cache()
    app = msal.PublicClientApplication(
        CLIENT_ID, authority=AUTHORITY, token_cache=cache
    )

    # Try silent acquisition first
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
        if result and "access_token" in result:
            _save_cache(cache)
            return result["access_token"]

    # Fall back to device code flow
    flow = app.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        st.error(f"Auth error: {flow.get('error_description', 'Unknown error')}")
        return None

    # Show device code in sidebar
    with st.sidebar:
        st.info(
            f"**Sign in to Microsoft**\n\n"
            f"1. Go to [{flow['verification_uri']}]({flow['verification_uri']})\n"
            f"2. Enter code: **{flow['user_code']}**\n\n"
            f"Waiting for sign-in..."
        )

    result = app.acquire_token_by_device_flow(flow)
    _save_cache(cache)

    if "access_token" in result:
        return result["access_token"]

    st.error(f"Auth failed: {result.get('error_description', 'Unknown error')}")
    return None
