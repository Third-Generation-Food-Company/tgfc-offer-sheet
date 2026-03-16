"""Load and process the TGFC PO Log from SharePoint via Microsoft Graph API."""

import io
import base64
import re
import requests
import pandas as pd
import streamlit as st
from config import SHAREPOINT_FILE_URL
from utils import parse_currency, parse_pct, parse_date, categorize_product


def _sharing_url_to_download_url(sharing_url: str) -> str:
    """Convert a OneDrive/SharePoint sharing URL to a Graph API download endpoint.

    Microsoft Graph API requires encoding the sharing URL as a base64 token:
    https://learn.microsoft.com/en-us/graph/api/shares-get
    """
    # Encode the sharing URL per Microsoft spec
    encoded = base64.urlsafe_b64encode(sharing_url.encode("utf-8")).decode("utf-8")
    # Remove trailing '=' padding and prepend 'u!'
    share_token = "u!" + encoded.rstrip("=")
    return f"https://graph.microsoft.com/v1.0/shares/{share_token}/driveItem/content"


def download_excel(access_token: str) -> bytes:
    """Download the Excel file from SharePoint and return raw bytes."""
    url = _sharing_url_to_download_url(SHAREPOINT_FILE_URL)
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = requests.get(url, headers=headers, timeout=60)
    resp.raise_for_status()
    return resp.content


def parse_po_log(excel_bytes: bytes) -> pd.DataFrame:
    """Parse the PO Log Excel file into a clean DataFrame.

    Handles the 34-column layout:
    Date, T, PO #, Customer PO, SO#, INV #, Vendor, Pickup Location,
    Item Description, Item #, Customer, P/U Date, Release #, Del Date,
    Pounds, Cases, Sale Price, Revenue, Discount, Rebate, Commish, PUA,
    Total Revenue, Purchase Price, Cost, Freight, Lumper Fee, Pallets,
    Storage, Other Exp, Total COGS, Profit, Split, Margin
    """
    # Read ALL sheets (tabs) and combine them
    all_sheets = pd.read_excel(
        io.BytesIO(excel_bytes), engine="openpyxl", sheet_name=None
    )

    frames = []
    for sheet_name, sheet_df in all_sheets.items():
        sheet_df.columns = [str(c).strip() for c in sheet_df.columns]
        # Skip sheets that don't look like PO data (no recognizable columns)
        if not any(col in sheet_df.columns for col in ("Date", "PO #", "Vendor", "Customer", "Profit")):
            continue
        sheet_df["_sheet"] = str(sheet_name)
        frames.append(sheet_df)

    if not frames:
        raise ValueError("No valid PO Log sheets found in the Excel file")

    df = pd.concat(frames, ignore_index=True)

    # Parse date
    df["date_parsed"] = df.iloc[:, 0].apply(parse_date)

    # Clean string columns
    col_map = {
        "po_num": "PO #",
        "vendor_clean": "Vendor",
        "customer_clean": "Customer",
        "carrier": "T",
        "item_desc": "Item Description",
    }
    for new_name, orig_name in col_map.items():
        if orig_name in df.columns:
            df[new_name] = df[orig_name].apply(
                lambda x: str(x).strip() if pd.notna(x) else ""
            )
        else:
            df[new_name] = ""

    # Parse numeric columns
    for col in ("Pounds", "Cases"):
        if col in df.columns:
            df[col + "_num"] = df[col].apply(
                lambda x: float(str(x).replace(",", "").strip())
                if pd.notna(x) and str(x).strip() not in ("", "-")
                else 0
            )
        else:
            df[col + "_num"] = 0

    currency_cols = [
        "Sale Price", "Revenue", "Discount", "Rebate", "Commish", "PUA",
        "Total Revenue", "Purchase Price", "Cost", "Freight", "Lumper Fee",
        "Pallets", "Storage", "Other Exp", "Total COGS", "Profit",
    ]
    for col in currency_cols:
        if col in df.columns:
            df[col + "_num"] = df[col].apply(parse_currency)
        else:
            df[col + "_num"] = 0.0

    if "Margin" in df.columns:
        df["margin_num"] = df["Margin"].apply(parse_pct)
    else:
        df["margin_num"] = 0.0

    if "Split" in df.columns:
        df["split_clean"] = df["Split"].apply(
            lambda x: str(x).strip() if pd.notna(x) else ""
        )
    else:
        df["split_clean"] = ""

    # Filter to active rows (has revenue, cost, or profit)
    df = df[
        (df["Total Revenue_num"].abs() > 0)
        | (df["Total COGS_num"].abs() > 0)
        | (df["Profit_num"].abs() > 0)
    ].copy()

    df = df[
        (df["customer_clean"] != "") & (df["customer_clean"] != "nan")
    ].copy()

    # Exclude non-vendor accounting codes from vendor column
    _NON_VENDORS = {"NSF/PP", "NSF", "PP", "N/A", "NA", "NONE", "TBD", ""}
    df["vendor_clean"] = df["vendor_clean"].apply(
        lambda v: v if v.upper() not in _NON_VENDORS else ""
    )

    # Add derived columns
    df["product_category"] = df["item_desc"].apply(categorize_product)
    df["quarter"] = df["date_parsed"].apply(
        lambda d: f"Q{(d.month - 1) // 3 + 1} {d.year}" if pd.notna(d) else "Unknown"
    )
    df["year"] = df["date_parsed"].apply(lambda d: d.year if pd.notna(d) else None)
    df["month"] = df["date_parsed"].apply(
        lambda d: d.strftime("%Y-%m") if pd.notna(d) else None
    )
    df["month_label"] = df["date_parsed"].apply(
        lambda d: d.strftime("%b %Y") if pd.notna(d) else None
    )

    return df


@st.cache_data(ttl=300, show_spinner="Fetching live data from SharePoint...")
def load_data(_access_token: str) -> pd.DataFrame:
    """Download and parse the PO Log. Cached for 5 minutes."""
    excel_bytes = download_excel(_access_token)
    return parse_po_log(excel_bytes)
