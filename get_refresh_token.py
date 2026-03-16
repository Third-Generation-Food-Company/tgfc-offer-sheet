"""One-time script to get a Dropbox refresh token."""
import webbrowser

APP_KEY = "7yelrur4v954tdl"
APP_SECRET = "qrn93ir4fab5a7r"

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
