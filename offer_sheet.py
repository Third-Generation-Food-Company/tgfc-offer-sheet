"""Offer sheet catalog builder and HTML generator using Item Master Sheet."""

import io
import base64
import pandas as pd
import requests
import streamlit as st
from datetime import date
from pathlib import Path
from config import (
    SHAREPOINT_FILE_URL, DROPBOX_TOKEN,
    DROPBOX_APP_KEY, DROPBOX_APP_SECRET, DROPBOX_REFRESH_TOKEN,
)

LOGO_PATH = Path(__file__).parent / "tgfc_logo.png"


def _dropbox_path_from_url(url: str) -> str:
    """Extract the Dropbox file path from an internal URL.

    Handles:
      /home/Specs?preview=filename.pdf  -> /Specs/filename.pdf
      /preview/Specs/filename.pdf?...   -> /Specs/filename.pdf
      /previews/Specs/filename.pdf?...  -> /Specs/filename.pdf
    """
    from urllib.parse import urlparse, parse_qs, unquote
    parsed = urlparse(url)
    path = unquote(parsed.path)

    # /home/Folder?preview=file
    if "/home/" in path:
        folder = path.split("/home/")[-1].rstrip("/")
        params = parse_qs(parsed.query)
        preview = params.get("preview", [""])[0]
        if preview:
            return f"/{folder}/{unquote(preview.replace('+', ' '))}"
        return f"/{folder}"

    # /preview/Folder/file or /previews/Folder/file
    for prefix in ("/preview/", "/previews/"):
        if prefix in path:
            return "/" + path.split(prefix)[-1]

    return ""


def _refresh_dropbox_token() -> str:
    """Use the refresh token to get a new short-lived access token."""
    if not (DROPBOX_APP_KEY and DROPBOX_APP_SECRET and DROPBOX_REFRESH_TOKEN):
        return ""
    try:
        resp = requests.post(
            "https://api.dropboxapi.com/oauth2/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": DROPBOX_REFRESH_TOKEN,
                "client_id": DROPBOX_APP_KEY,
                "client_secret": DROPBOX_APP_SECRET,
            },
            timeout=15,
        )
        if resp.status_code == 200:
            token = resp.json().get("access_token", "")
            try:
                st.session_state.dropbox_token = token
            except Exception:
                pass
            return token
    except Exception:
        pass
    return ""


def _get_active_dropbox_token() -> str:
    """Get a valid Dropbox token, auto-refreshing if needed."""
    # Check session state first
    try:
        token = st.session_state.get("dropbox_token", "")
        if token:
            return token
    except Exception:
        pass
    # Try static token from config
    if DROPBOX_TOKEN:
        return DROPBOX_TOKEN
    # Auto-refresh using refresh token
    return _refresh_dropbox_token()


def _get_dropbox_root_namespace() -> str:
    """Get the root namespace ID for Dropbox Business accounts.

    Business accounts store files in a team root namespace that differs
    from the user's home namespace.  We cache the result so we only call
    the API once per session.
    """
    token = _get_active_dropbox_token()
    if not token:
        return ""
    if hasattr(_get_dropbox_root_namespace, "_cached"):
        return _get_dropbox_root_namespace._cached
    try:
        resp = requests.post(
            "https://api.dropboxapi.com/2/users/get_current_account",
            headers={"Authorization": f"Bearer {token}"},
            timeout=15,
        )
        resp.raise_for_status()
        root_info = resp.json().get("root_info", {})
        ns = root_info.get("root_namespace_id", "")
        _get_dropbox_root_namespace._cached = ns
        return ns
    except Exception:
        _get_dropbox_root_namespace._cached = ""
        return ""


def check_dropbox_token() -> bool:
    """Check if the current Dropbox token is valid. Auto-refreshes if needed."""
    token = _get_active_dropbox_token()
    if not token:
        return False
    try:
        resp = requests.post(
            "https://api.dropboxapi.com/2/users/get_current_account",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        if resp.status_code == 200:
            return True
        # Token expired — try to refresh
        new_token = _refresh_dropbox_token()
        if new_token:
            return True
        return False
    except Exception:
        return False


def _download_from_dropbox(file_path: str) -> bytes:
    """Download a file from Dropbox using the API.

    Automatically uses the team root namespace for Business accounts.

    Args:
        file_path: Dropbox path like /Specs/filename.pdf
    Returns:
        File content bytes, or empty bytes on failure.
    """
    token = _get_active_dropbox_token()
    if not token or not file_path:
        return b""
    import json
    headers = {
        "Authorization": f"Bearer {token}",
        "Dropbox-API-Arg": json.dumps({"path": file_path}),
    }
    root_ns = _get_dropbox_root_namespace()
    if root_ns:
        headers["Dropbox-API-Path-Root"] = json.dumps(
            {".tag": "root", "root": root_ns}
        )
    try:
        resp = requests.post(
            "https://content.dropboxapi.com/2/files/download",
            headers=headers,
            timeout=30,
        )
        resp.raise_for_status()
        return resp.content
    except Exception:
        return b""


def _fix_dropbox_url(url: str) -> str:
    """Convert Dropbox sharing URL to direct download.

    Preserves rlkey and other auth params — only changes dl=0 to dl=1.
    """
    if "dropbox.com" not in url:
        return url
    from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
    parsed = urlparse(url)
    params = parse_qs(parsed.query, keep_blank_values=True)
    params["dl"] = ["1"]
    new_query = urlencode(params, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def _detect_file_type(content: bytes, url: str) -> str:
    """Detect file type from magic bytes, falling back to URL extension."""
    if content[:4] == b"%PDF":
        return "application/pdf"
    if content[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if content[:2] == b"\xff\xd8":
        return "image/jpeg"
    if content[:4] == b"GIF8":
        return "image/gif"
    # Fall back to URL extension
    path = url.split("?")[0].lower()
    if path.endswith(".pdf"):
        return "application/pdf"
    if path.endswith(".png"):
        return "image/png"
    if path.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    return "application/octet-stream"


def _ext_for_mime(mime: str) -> str:
    """Return file extension for a MIME type."""
    if "pdf" in mime:
        return ".pdf"
    if "png" in mime:
        return ".png"
    if "jpeg" in mime or "jpg" in mime:
        return ".jpg"
    if "gif" in mime:
        return ".gif"
    return ".pdf"


def fetch_image_as_base64(url: str) -> str:
    """Download an image URL and return base64-encoded string."""
    if not url or url in ("", "nan", "0"):
        return ""
    # Try Dropbox API for internal paths
    if "dropbox.com" in url:
        dbx_path = _dropbox_path_from_url(url)
        if dbx_path:
            content = _download_from_dropbox(dbx_path)
            if content:
                detected = _detect_file_type(content, dbx_path)
                if "image" in detected:
                    return base64.b64encode(content).decode("utf-8")
        # Fallback to direct URL with dl=1
        url = _fix_dropbox_url(url)
    try:
        resp = requests.get(url, timeout=15, allow_redirects=True)
        resp.raise_for_status()
        detected = _detect_file_type(resp.content, url)
        if "image" in detected:
            return base64.b64encode(resp.content).decode("utf-8")
    except Exception:
        pass
    return ""


def _build_file_result(content: bytes, source_path: str) -> dict:
    """Build a file result dict from raw bytes."""
    detected = _detect_file_type(content, source_path)
    ext = _ext_for_mime(detected)
    # Get filename from path
    fname_part = source_path.split("/")[-1].split("?")[0]
    if fname_part and "." in fname_part and len(fname_part) < 100:
        fname = fname_part
    else:
        fname = "spec_sheet" + ext
    if not fname.lower().endswith(ext):
        fname = fname.rsplit(".", 1)[0] + ext if "." in fname else fname + ext
    return {
        "data": base64.b64encode(content).decode("utf-8"),
        "name": fname,
        "type": detected,
        "raw_bytes": content,
    }


def fetch_file_as_base64(url: str) -> dict:
    """Download any file from URL and return {data, name, type}.

    Uses Dropbox API for internal paths, falls back to direct HTTP.
    """
    if not url or url in ("", "nan", "0"):
        return {}
    # Try Dropbox API for internal paths
    if "dropbox.com" in url:
        dbx_path = _dropbox_path_from_url(url)
        if dbx_path:
            content = _download_from_dropbox(dbx_path)
            if content and not content.startswith(b"<!DOCTYPE"):
                return _build_file_result(content, dbx_path)
        # Fallback to direct URL
        url = _fix_dropbox_url(url)
    try:
        resp = requests.get(url, timeout=30, allow_redirects=True)
        resp.raise_for_status()
        if resp.content.startswith(b"<!DOCTYPE"):
            return {}
        return _build_file_result(resp.content, url)
    except Exception:
        pass
    return {}


MASTER_SHEET_URL = (
    "https://netorgft5340487-my.sharepoint.com/:x:/r/personal/max_thetgfc_com/"
    "_layouts/15/Doc.aspx?sourcedoc=%7B6D5A3410-B3B8-4896-8729-F0B29E030AFF%7D"
    "&file=TGFC%20Item%20Master%20Sheet.xlsx&action=default&mobileredirect=true"
)


def _sharing_url_to_download_url(sharing_url: str) -> str:
    """Convert a OneDrive/SharePoint sharing URL to a Graph API download endpoint."""
    encoded = base64.urlsafe_b64encode(sharing_url.encode("utf-8")).decode("utf-8")
    share_token = "u!" + encoded.rstrip("=")
    return f"https://graph.microsoft.com/v1.0/shares/{share_token}/driveItem/content"


@st.cache_data(ttl=300, show_spinner="Loading Item Master Sheet...")
def load_master_sheet(_access_token: str) -> pd.DataFrame:
    """Download and parse the TGFC Item Master Sheet from SharePoint."""
    import openpyxl

    url = _sharing_url_to_download_url(MASTER_SHEET_URL)
    headers = {"Authorization": f"Bearer {_access_token}"}
    resp = requests.get(url, headers=headers, timeout=60)
    resp.raise_for_status()

    df = pd.read_excel(io.BytesIO(resp.content), sheet_name="Master Sheet", engine="openpyxl")
    df.columns = [str(c).strip() for c in df.columns]

    # Extract actual hyperlink URLs from Spec Link and Photo Link columns.
    # pandas only reads display text; openpyxl gives us the real URLs.
    wb = openpyxl.load_workbook(io.BytesIO(resp.content), data_only=True)
    ws = wb["Master Sheet"]

    # Build column letter -> column name mapping from header row
    header_map = {}
    for cell in ws[1]:
        col_name = str(cell.value).strip() if cell.value else ""
        header_map[col_name] = cell.column  # 1-based column index

    link_cols = ["Spec Link", "Photo Link"]
    for col_name in link_cols:
        if col_name in header_map and col_name in df.columns:
            col_idx = header_map[col_name]
            urls = []
            for row_idx in range(2, ws.max_row + 1):  # skip header
                cell = ws.cell(row=row_idx, column=col_idx)
                if cell.hyperlink and cell.hyperlink.target:
                    urls.append(cell.hyperlink.target)
                else:
                    urls.append("")
            # Align with DataFrame (may have fewer rows after filtering)
            if len(urls) >= len(df):
                df[col_name] = urls[: len(df)]

    wb.close()

    # Drop empty rows
    df = df.dropna(subset=["Item Description"]).copy()
    df = df[df["Item Description"].str.strip() != ""].copy()

    # Clean up columns
    for col in df.columns:
        if df[col].dtype == object:
            df[col] = df[col].fillna("").astype(str).str.strip()

    return df


def generate_offer_html(items, images=None, specs=None, company_info=None, prepared_by=None):
    """Generate a professional HTML offer sheet from Master Sheet data.

    Args:
        items: list of dicts with keys from the Master Sheet plus editable overrides:
            item_desc, item_num, category, vendor_brand, pack_config,
            case_weight, ti_hi, dating, cases_avail,
            price_per_lb, price_per_case, spec_notes
        images: dict mapping item_desc -> base64 image string
        specs: dict mapping item_desc -> {data, name, type} for spec sheets
        company_info: dict with company details
    """
    if company_info is None:
        company_info = {
            "name": "Third Generation Food Company",
            "short": "TGFC",
            "tagline": "Quality Products, Competitive Pricing",
            "contact": "",
            "phone": "",
            "email": "",
        }

    if images is None:
        images = {}
    if specs is None:
        specs = {}

    today_str = date.today().strftime("%m/%d/%Y")

    # Load logo
    logo_b64 = ""
    if LOGO_PATH.exists():
        logo_b64 = base64.b64encode(LOGO_PATH.read_bytes()).decode("utf-8")

    # Group items by category
    categories = {}
    for item in items:
        cat = item.get("category", "Other")
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(item)

    # Build product rows
    product_html = ""
    for cat_name in sorted(categories.keys()):
        cat_items = categories[cat_name]
        product_html += f"""
        <div class="category-section">
            <div class="category-header">{cat_name}</div>
            <table class="product-table">
                <tr>
                    <th style="width: 50px;"></th>
                    <th>Description</th>
                    <th style="width: 50px;">Item #</th>
                    <th style="white-space: nowrap;">Vendor / Brand</th>
                    <th style="width: 38px;">Pack</th>
                    <th style="width: 52px;">Net Wt</th>
                    <th style="width: 36px;">Ti/Hi</th>
                    <th style="width: 60px;">Dating</th>
                    <th style="width: 42px;">Cases</th>
                    <th style="width: 56px;">$/Lb</th>
                    <th style="width: 56px;">$/Case</th>
                    <th style="width: 50px;">Spec</th>
                    <th>Notes</th>
                </tr>
"""
        for item in cat_items:
            desc = item.get("item_desc", "")
            item_num = item.get("item_num", "")
            vendor_brand = item.get("vendor_brand", "")
            pack = item.get("pack_config", "")
            case_wt = item.get("case_weight", "")
            ti_hi = item.get("ti_hi", "")
            dating = item.get("dating", "")
            cases_avail = item.get("cases_avail", "")
            price_lb = item.get("price_per_lb", 0)
            price_case = item.get("price_per_case", 0)
            notes = item.get("spec_notes", "")

            # Image: uploaded base64 > download from link > placeholder
            img_data = images.get(desc)
            image_link = item.get("image_link", "")
            if img_data:
                img_html = f'<img src="data:image/png;base64,{img_data}" class="product-img" />'
            elif image_link and image_link not in ("", "nan", "0"):
                fetched = fetch_image_as_base64(image_link)
                if fetched:
                    img_html = f'<img src="data:image/png;base64,{fetched}" class="product-img" />'
                else:
                    img_html = '<div class="img-placeholder"></div>'
            else:
                img_html = '<div class="img-placeholder"></div>'

            price_lb_str = f"${price_lb:,.4f}" if price_lb else ""
            price_case_str = f"${price_case:,.2f}" if price_case else ""

            # Spec sheet: uploaded attachment > download from link > nothing
            spec_data = specs.get(desc)
            spec_link = item.get("spec_link", "")
            spec_html = ""
            if not spec_data and spec_link and spec_link not in ("", "nan", "0"):
                spec_data = fetch_file_as_base64(spec_link)
            if spec_data:
                mime = spec_data.get("type", "application/pdf")
                fname = spec_data.get("name", "spec")
                b64 = spec_data.get("data", "")
                if b64:
                    if "pdf" in mime:
                        spec_html = f'<a href="data:{mime};base64,{b64}" download="{fname}" class="spec-link">&#128196; Spec</a>'
                    else:
                        spec_html = f'<a href="data:{mime};base64,{b64}" download="{fname}" class="spec-link">&#128247; Spec</a>'

            product_html += f"""
                <tr>
                    <td style="text-align:center;">{img_html}</td>
                    <td>{desc}</td>
                    <td>{item_num}</td>
                    <td>{vendor_brand}</td>
                    <td>{pack}</td>
                    <td>{case_wt}</td>
                    <td>{ti_hi}</td>
                    <td>{dating}</td>
                    <td>{cases_avail}</td>
                    <td>{price_lb_str}</td>
                    <td>{price_case_str}</td>
                    <td>{spec_html}</td>
                    <td>{notes}</td>
                </tr>
"""
        product_html += """
            </table>
        </div>
"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>TGFC Product Offer Sheet</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            font-size: 10px; line-height: 1.4; color: #333;
            padding: 25px 30px; max-width: 11in; margin: 0 auto;
        }}

        /* Header */
        .header {{
            background: linear-gradient(135deg, #2c5282, #1a365d);
            color: white; padding: 20px 25px; border-radius: 6px;
            margin-bottom: 20px; display: flex; align-items: center; gap: 20px;
        }}
        .header-logo {{
            width: 80px; height: auto; flex-shrink: 0;
        }}
        .header-text {{ flex: 1; }}
        .header h1 {{ font-size: 22px; margin-bottom: 4px; }}
        .header .tagline {{ font-size: 14px; font-weight: bold; color: #ffffff; margin-bottom: 4px; }}
        .header .date {{ font-size: 12px; font-weight: bold; color: #ffffff; margin-top: 4px; }}
        .header .prepared-by {{ font-size: 11px; color: #cbd5e0; margin-top: 4px; }}

        /* Category sections */
        .category-section {{ margin-bottom: 16px; }}
        .category-header {{
            background-color: #2c5282; color: white;
            padding: 5px 12px; font-size: 12px; font-weight: 600;
            border-radius: 3px 3px 0 0;
        }}

        /* Product table */
        .product-table {{
            width: 100%; border-collapse: collapse;
            font-size: 11px; margin-bottom: 2px;
        }}
        .product-table th {{
            background-color: #e2e8f0; color: #2c5282;
            padding: 5px 8px; text-align: left !important;
            font-weight: 600; font-size: 9px;
            text-transform: uppercase; letter-spacing: 0.3px;
            border: 1px solid #e2e8f0;
        }}
        .product-table td {{
            padding: 6px 8px; border: 1px solid #e2e8f0;
            vertical-align: middle;
        }}
        .product-table tr:nth-child(even) {{ background-color: #f7fafc; }}
        .spec-link {{ color: #2c5282; text-decoration: none; font-weight: 600; }}
        .spec-link:hover {{ text-decoration: underline; }}

        /* Images */
        .product-img {{
            width: 45px; height: 45px; object-fit: cover;
            border-radius: 3px; border: 1px solid #e2e8f0;
            cursor: pointer; transition: opacity 0.15s;
        }}
        .product-img:hover {{ opacity: 0.8; }}
        .img-placeholder {{
            width: 45px; height: 45px; background: #edf2f7;
            border-radius: 3px; border: 1px dashed #cbd5e0;
            margin: 0 auto;
        }}

        /* Lightbox */
        .lightbox {{
            display: none; position: fixed; top: 0; left: 0;
            width: 100%; height: 100%; background: rgba(0,0,0,0.75);
            z-index: 9999; justify-content: center; align-items: center;
            cursor: pointer;
        }}
        .lightbox.active {{ display: flex; }}
        .lightbox img {{
            max-width: 90vw; max-height: 90vh; object-fit: contain;
            border-radius: 6px; box-shadow: 0 8px 32px rgba(0,0,0,0.4);
        }}

        /* Footer */
        .footer {{
            margin-top: 25px; padding-top: 12px;
            border-top: 2px solid #2c5282;
            font-size: 9px; color: #666;
        }}
        .footer .company {{ font-weight: 600; color: #2c5282; font-size: 10px; }}
        .footer .terms {{ margin-top: 6px; font-style: italic; }}

        /* Print - landscape for wide table */
        @media print {{
            @page {{ size: landscape; margin: 0.3in; }}
            body {{ padding: 0; }}
            .header {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
            .category-header {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
            .product-table th {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
            .product-table tr:nth-child(even) {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
        }}
    </style>
</head>
<body>
    <div class="header">
        {'<img src="data:image/png;base64,' + logo_b64 + '" class="header-logo" alt="TGFC Logo" />' if logo_b64 else ''}
        <div class="header-text">
            <h1>{company_info['name']}</h1>
            <div class="tagline">{company_info.get('tagline', 'Product Offer Sheet')}</div>
            <div class="date">Offer Date: {today_str}</div>
            {'<div class="prepared-by">Prepared by: ' + prepared_by.get("name", "") + (' | ' + prepared_by.get("email", "") if prepared_by.get("email") else "") + (' | ' + prepared_by.get("phone", "") if prepared_by.get("phone") else "") + '</div>' if prepared_by and prepared_by.get("name") else ""}
        </div>
    </div>

    {product_html}

    <div class="footer" style="text-align: center;">
        {'<img src="data:image/png;base64,' + logo_b64 + '" style="height: 40px; margin-bottom: 8px;" /><br/>' if logo_b64 else ''}
        <div class="terms">Prices subject to change. Availability may vary. Contact us for current pricing and lead times.</div>
        <div style="margin-top: 4px;">Confidential - For intended recipient only</div>
    </div>

    <div class="lightbox" id="lightbox" onclick="this.classList.remove('active')">
        <img id="lightbox-img" src="" alt="" />
    </div>
    <script>
        document.querySelectorAll('.product-img').forEach(function(img) {{
            img.addEventListener('click', function() {{
                var lb = document.getElementById('lightbox');
                document.getElementById('lightbox-img').src = this.src;
                lb.classList.add('active');
            }});
        }});
    </script>
</body>
</html>"""

    return html


def _build_email_content(items, images=None, specs=None, company_info=None, prepared_by=None):
    """Build email HTML body, inline images, and file attachments.

    Shared helper used by both generate_offer_email() and create_outlook_draft().

    Returns:
        (email_html, cid_images, attachments) where:
        - email_html: str - the full HTML body with CID references
        - cid_images: dict mapping cid_id -> (raw_bytes, mime_subtype)
        - attachments: list of (filename, raw_bytes, mime_type)
    """
    import hashlib

    if company_info is None:
        company_info = {
            "name": "Third Generation Food Company",
            "short": "TGFC",
            "tagline": "Quality Products, Competitive Pricing",
            "contact": "",
            "phone": "",
            "email": "",
        }
    if images is None:
        images = {}
    if specs is None:
        specs = {}

    today_str = date.today().strftime("%m/%d/%Y")

    cid_images = {}  # cid_id -> (bytes, mime_subtype)
    attachments = []  # (filename, bytes, mime_type)

    # Logo
    logo_cid = ""
    if LOGO_PATH.exists():
        logo_bytes = LOGO_PATH.read_bytes()
        logo_cid = "tgfc_logo"
        cid_images[logo_cid] = (logo_bytes, "png")

    # Group items by category
    categories = {}
    for item in items:
        cat = item.get("category", "Other")
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(item)

    # Build vertical product cards — centered layout
    product_html = ""

    for cat_name in sorted(categories.keys()):
        cat_items = categories[cat_name]
        product_html += f"""
<table width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:4px;">
<tr><td style="background-color:#2c5282;color:white;padding:8px 12px;font-size:13px;font-weight:600;border-radius:4px 4px 0 0;text-align:center;">{cat_name}</td></tr>
</table>"""

        for item in cat_items:
            desc = item.get("item_desc", "")
            item_num = item.get("item_num", "")
            vendor_brand = item.get("vendor_brand", "")
            pack = item.get("pack_config", "")
            case_wt = item.get("case_weight", "")
            ti_hi = item.get("ti_hi", "")
            dating = item.get("dating", "")
            cases_avail = item.get("cases_avail", "")
            price_lb = item.get("price_per_lb", 0)
            price_case = item.get("price_per_case", 0)
            notes = item.get("spec_notes", "")

            # Image: embed as CID
            img_data = images.get(desc)
            image_link = item.get("image_link", "")
            img_bytes = None
            if img_data:
                img_bytes = base64.b64decode(img_data)
            elif image_link and image_link not in ("", "nan", "0"):
                fetched = fetch_image_as_base64(image_link)
                if fetched:
                    img_bytes = base64.b64decode(fetched)

            if img_bytes:
                cid_id = "img_" + hashlib.md5(desc.encode()).hexdigest()[:10]
                cid_images[cid_id] = (img_bytes, "png")
                img_html = f'<img src="cid:{cid_id}" width="300" style="max-width:100%;height:auto;border-radius:4px;border:1px solid #e2e8f0;" />'
            else:
                img_html = ""

            price_lb_str = f"${price_lb:,.4f}" if price_lb else ""
            price_case_str = f"${price_case:,.2f}" if price_case else ""

            # Spec sheet: embed inline as CID image or attach as file
            spec_data = specs.get(desc)
            spec_link = item.get("spec_link", "")
            spec_note = ""
            if not spec_data and spec_link and spec_link not in ("", "nan", "0"):
                spec_data = fetch_file_as_base64(spec_link)
            if spec_data:
                raw = spec_data.get("raw_bytes") or (base64.b64decode(spec_data["data"]) if spec_data.get("data") else None)
                fname = spec_data.get("name", f"spec_{desc[:20]}.pdf")
                mime = spec_data.get("type", "application/pdf")
                if raw:
                    if "image" in mime:
                        spec_cid = "spec_" + hashlib.md5(desc.encode()).hexdigest()[:10]
                        sub = "png" if "png" in mime else "jpeg"
                        cid_images[spec_cid] = (raw, sub)
                        spec_note = f'<img src="cid:{spec_cid}" width="100" style="border:1px solid #ccc;" />'
                    else:
                        attachments.append((fname, raw, mime))
                        spec_note = f"<span style='color:#2c5282;font-weight:600;'>&#128196; Attached</span>"

            # Build product card: centered header + image, then centered data table
            product_html += f"""
<table width="100%" cellpadding="0" cellspacing="0" style="margin-bottom:16px;background-color:#ffffff;">
    <tr><td style="text-align:center;padding:6px 12px;font-size:14px;font-weight:700;color:#1a365d;background-color:#edf2f7;">{desc}</td></tr>"""
            if img_html:
                product_html += f"""
    <tr><td style="text-align:center;padding:12px;">{img_html}</td></tr>"""

            # Blank space between header/image and data table
            product_html += f"""
    <tr><td style="padding:8px 0;"></td></tr>
    <tr><td style="text-align:center;padding:0 12px 12px;">
        <table cellpadding="0" cellspacing="0" style="margin:0 auto;border:2px solid #2c5282;border-radius:4px;">"""

            fields = [
                ("ITEM #", item_num),
                ("VENDOR / BRAND", vendor_brand),
                ("PACK", pack),
                ("NET WEIGHT", case_wt),
                ("TI / HI", ti_hi),
                ("DATING", dating),
                ("CASES AVAILABLE", cases_avail),
                ("PRICE / LB", price_lb_str),
                ("PRICE / CASE", price_case_str),
                ("SPEC SHEET", spec_note),
                ("NOTES", notes),
            ]
            row_idx = 0
            for label, value in fields:
                if value:
                    if row_idx % 2 == 0:
                        bg = "#edf2f7"
                        label_color = "#1a365d"
                        val_color = "#1a365d"
                    else:
                        bg = "#2c5282"
                        label_color = "#ffffff"
                        val_color = "#ffffff"
                    product_html += f"""
            <tr style="background-color:{bg};">
                <td style="padding:8px 14px;font-size:11px;font-weight:700;color:{label_color};white-space:nowrap;vertical-align:middle;">{label}</td>
                <td style="padding:8px 14px;font-size:13px;color:{val_color};vertical-align:middle;">{value}</td>
            </tr>"""
                    row_idx += 1

            product_html += """
        </table>
    </td></tr>
</table>
"""

    # Build email HTML (inline styles only — email clients strip <style> blocks)
    logo_img = f'<img src="cid:{logo_cid}" width="80" style="vertical-align:middle;" />' if logo_cid else ""

    email_html = f"""<html><body style="font-family:Arial,Helvetica,sans-serif;font-size:10px;color:#333;margin:0;padding:20px;">
<table width="100%" cellpadding="0" cellspacing="0"><tr>
    <td style="background-color:#1a365d;color:#ffffff;padding:20px 25px;border-radius:6px;">
        <table><tr>
            <td style="padding-right:15px;">{logo_img}</td>
            <td style="color:#ffffff;">
                <div style="font-size:22px;font-weight:bold;margin-bottom:4px;color:#ffffff;">{company_info['name']}</div>
                <div style="font-size:14px;font-weight:bold;color:#ffffff;margin-bottom:4px;">{company_info.get('tagline', 'Product Offer Sheet')}</div>
                <div style="font-size:12px;font-weight:bold;color:#ffffff;margin-top:4px;">Offer Date: {today_str}</div>
                {'<div style="font-size:11px;color:#cbd5e0;margin-top:4px;">Prepared by: ' + prepared_by.get("name", "") + (' | ' + prepared_by.get("email", "") if prepared_by.get("email") else "") + (' | ' + prepared_by.get("phone", "") if prepared_by.get("phone") else "") + '</div>' if prepared_by and prepared_by.get("name") else ""}
            </td>
        </tr></table>
    </td>
</tr></table>
<br/>
{product_html}

<table width="100%" style="border-top:2px solid #2c5282;padding-top:12px;font-size:9px;color:#666;">
<tr><td style="text-align:center;">
    {f'<img src="cid:{logo_cid}" width="60" style="margin-bottom:8px;" /><br/>' if logo_cid else ""}
    <div style="font-style:italic;">Prices subject to change. Availability may vary. Contact us for current pricing and lead times.</div>
    <div style="margin-top:4px;">Confidential - For intended recipient only</div>
</td></tr>
</table>
</body></html>"""

    return email_html, cid_images, attachments


def generate_offer_email(items, images=None, specs=None, company_info=None,
                         subject="TGFC Product Offer Sheet", to_email="",
                         prepared_by=None):
    """Generate a .eml file with the offer sheet as an inline HTML email.

    Images are embedded as CID attachments (works in all email clients).
    Spec sheets are included as file attachments.
    Returns the raw .eml bytes.
    """
    from email.mime.multipart import MIMEMultipart
    from email.mime.text import MIMEText
    from email.mime.image import MIMEImage
    from email.mime.application import MIMEApplication
    from email.mime.base import MIMEBase
    from email import encoders

    email_html, cid_images, attachments = _build_email_content(
        items, images, specs, company_info, prepared_by=prepared_by
    )

    if company_info is None:
        company_info = {}

    # Assemble MIME message
    msg = MIMEMultipart("related")
    msg["Subject"] = subject
    from_email = (prepared_by or {}).get("email") or company_info.get("email", "")
    from_name = (prepared_by or {}).get("name", "")
    if from_name and from_email:
        msg["From"] = f"{from_name} <{from_email}>"
    elif from_email:
        msg["From"] = from_email
    msg["To"] = to_email

    msg.attach(MIMEText(email_html, "html"))

    # Attach inline images (CID)
    for cid_id, (img_raw, subtype) in cid_images.items():
        mime_img = MIMEImage(img_raw, _subtype=subtype)
        mime_img.add_header("Content-ID", f"<{cid_id}>")
        mime_img.add_header("Content-Disposition", "inline", filename=f"{cid_id}.{subtype}")
        msg.attach(mime_img)

    # Attach spec sheet files
    for fname, raw_bytes, mime_type in attachments:
        maintype, _, subtype = mime_type.partition("/")
        if maintype == "application":
            att = MIMEApplication(raw_bytes, _subtype=subtype or "octet-stream")
        else:
            att = MIMEBase(maintype, subtype or "octet-stream")
            att.set_payload(raw_bytes)
            encoders.encode_base64(att)
        att.add_header("Content-Disposition", "attachment", filename=fname)
        msg.attach(att)

    return msg.as_bytes()


def create_outlook_draft(access_token, items, images=None, specs=None,
                         company_info=None,
                         subject="TGFC Product Offer Sheet",
                         prepared_by=None):
    """Create a draft email in Outlook via Microsoft Graph API.

    Uses the same HTML and attachments as generate_offer_email() but sends
    them to the Graph API to create a draft in the user's mailbox.

    Returns:
        dict with 'id' (message ID) and 'webLink' (URL to open in Outlook),
        or raises on failure.
    """
    email_html, cid_images, file_attachments = _build_email_content(
        items, images, specs, company_info, prepared_by=prepared_by
    )

    # Build Graph API attachments list
    graph_attachments = []

    # Inline images (CID)
    for cid_id, (img_raw, subtype) in cid_images.items():
        graph_attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": f"{cid_id}.{subtype}",
            "contentType": f"image/{subtype}",
            "contentBytes": base64.b64encode(img_raw).decode("utf-8"),
            "isInline": True,
            "contentId": cid_id,
        })

    # File attachments (spec sheets)
    for fname, raw_bytes, mime_type in file_attachments:
        graph_attachments.append({
            "@odata.type": "#microsoft.graph.fileAttachment",
            "name": fname,
            "contentType": mime_type,
            "contentBytes": base64.b64encode(raw_bytes).decode("utf-8"),
            "isInline": False,
        })

    # Create draft via Graph API
    payload = {
        "subject": subject,
        "body": {
            "contentType": "HTML",
            "content": email_html,
        },
        "attachments": graph_attachments,
    }

    # Use /users/{email}/messages for app-only auth, fall back to /me
    if prepared_by and prepared_by.get("email"):
        mailbox = f"users/{prepared_by['email']}"
    else:
        mailbox = "me"

    resp = requests.post(
        f"https://graph.microsoft.com/v1.0/{mailbox}/messages",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    return {
        "id": data.get("id", ""),
        "webLink": data.get("webLink", ""),
    }
