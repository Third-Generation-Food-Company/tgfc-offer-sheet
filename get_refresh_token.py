"""One-time script to get a Dropbox refresh token."""
import os
import webbrowser
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

APP_KEY = os.getenv("DROPBOX_APP_KEY", "")
APP_SECRET = os.getenv("DROPBOX_APP_SECRET", "")

if not APP_KEY or not APP_SECRET:
    print("ERROR: Set DROPBOX_APP_KEY and DROPBOX_APP_SECRET in your .env file first.")
    raise SystemExit(1)

url = (
    f"https://www.dropbox.com/oauth2/authorize"
    f"?client_id={APP_KEY}"
    f"&response_type=code"
    f"&token_access_type=offline"
)

print("Opening browser for Dropbox authorization...")
print(f"If it doesn't open, go to:\n{url}\n")
webbrowser.open(url)

code = input("Paste the authorization code here: ").strip()

import requests
resp = requests.post(
    "https://api.dropboxapi.com/oauth2/token",
    data={
        "code": code,
        "grant_type": "authorization_code",
        "client_id": APP_KEY,
        "client_secret": APP_SECRET,
    },
)

if resp.status_code == 200:
    data = resp.json()
    print(f"\n✅ Success!\n")
    print(f"Refresh token: {data['refresh_token']}")
    print(f"\nAdd this to your .env and Streamlit secrets:")
    print(f'DROPBOX_REFRESH_TOKEN = "{data["refresh_token"]}"')
    print(f'DROPBOX_APP_KEY = "{APP_KEY}"')
    print(f'DROPBOX_APP_SECRET = "{APP_SECRET}"')
else:
    print(f"\n❌ Error: {resp.text}")
