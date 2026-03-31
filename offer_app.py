"""TGFC Offer Sheet Builder - Standalone App"""

import base64
import json
import pandas as pd
import streamlit as st
from datetime import date
from pathlib import Path
from auth import get_access_token
from offer_sheet import (
    load_master_sheet, generate_offer_html, generate_offer_email,
    create_outlook_draft, fetch_image_as_base64, fetch_file_as_base64,
    check_dropbox_token,
)


def _vendor_brand(vendor, brand):
    v, b = str(vendor).strip(), str(brand).strip()
    v = "" if v in ("", "nan", "0") else v
    b = "" if b in ("", "nan", "0") else b
    if v and b and v != b:
        return f"{v} / {b}"
    return v or b or ""


def _clean_int(v):
    """Format a numeric value as integer (no decimals)."""
    s = str(v).strip() if v else ""
    if s in ("", "nan", "0", "0.0", "None"):
        return ""
    try:
        return str(int(float(s)))
    except (ValueError, TypeError):
        return s


def _ti_hi(ti, hi):
    t = _clean_int(ti)
    h = _clean_int(hi)
    if t and h:
        return f"{t}x{h}"
    return t or h or ""

st.set_page_config(
    page_title="TGFC Offer Sheet Builder",
    page_icon="📋",
    layout="wide",
)

# ── Password Gate ──────────────────────────────────────────────────
import os

try:
    APP_PASSWORD = st.secrets["APP_PASSWORD"]
except (KeyError, FileNotFoundError):
    APP_PASSWORD = os.environ.get("APP_PASSWORD", "")

if APP_PASSWORD:
    if "authenticated" not in st.session_state:
        st.session_state.authenticated = False

    if not st.session_state.authenticated:
        st.title("TGFC Offer Sheet Builder")
        pw = st.text_input("Enter password to continue:", type="password")
        if pw:
            if pw == APP_PASSWORD:
                st.session_state.authenticated = True
                st.rerun()
            else:
                st.error("Incorrect password.")
        st.stop()

st.markdown("""<style>
    .kpi-card {
        background: #f7fafc;
        border-left: 4px solid #2c5282;
        padding: 12px 16px;
        border-radius: 4px;
        margin-bottom: 8px;
    }
</style>""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
st.sidebar.title("TGFC Offer Sheet")

token = get_access_token()
if not token:
    st.stop()

st.sidebar.success("Connected to SharePoint")

# ---------------------------------------------------------------------------
# Dropbox token management
# ---------------------------------------------------------------------------
if "dropbox_token" not in st.session_state:
    from config import DROPBOX_TOKEN
    st.session_state.dropbox_token = DROPBOX_TOKEN

# Auto-refresh on startup if token is missing or expired
from offer_sheet import _refresh_dropbox_token
if not st.session_state.get("dropbox_token"):
    refreshed = _refresh_dropbox_token()
    if refreshed:
        st.session_state.dropbox_token = refreshed

dbx_valid = check_dropbox_token()
# If check failed, try one more refresh
if not dbx_valid:
    refreshed = _refresh_dropbox_token()
    if refreshed:
        st.session_state.dropbox_token = refreshed
        dbx_valid = True
if dbx_valid:
    st.sidebar.success("Dropbox connected")
else:
    st.sidebar.warning("Dropbox token expired")
    st.sidebar.markdown(
        "[Generate new token](https://www.dropbox.com/developers/apps) "
        "→ open your app → Generate access token"
    )
    new_token = st.sidebar.text_input(
        "Paste new Dropbox token:", key="dbx_token_input", type="password"
    )
    if new_token:
        st.session_state.dropbox_token = new_token
        # Clear cached namespace so it re-fetches
        from offer_sheet import _get_dropbox_root_namespace
        if hasattr(_get_dropbox_root_namespace, "_cached"):
            del _get_dropbox_root_namespace._cached
        # Save to .env for persistence (local only)
        env_path = Path(__file__).parent / ".env"
        if env_path.exists():
            import re
            env_text = env_path.read_text()
            env_text = re.sub(
                r"DROPBOX_TOKEN=.*",
                f"DROPBOX_TOKEN={new_token}",
                env_text,
            )
            env_path.write_text(env_text)
        else:
            st.sidebar.info(
                "Token active for this session. Update **DROPBOX_TOKEN** "
                "in Streamlit Cloud secrets for permanent change."
            )
        st.sidebar.success("Token updated!")
        st.rerun()

# ---------------------------------------------------------------------------
# User / Prepared By
# ---------------------------------------------------------------------------
TEAM_MEMBERS = {
    "Mitch Goldberger": {"email": "mitch@thetgfc.com", "phone": "651-497-8067"},
    "Max Goldberger": {"email": "max@thetgfc.com", "phone": "612-803-1321"},
    "Taylor Derrickson": {"email": "taylor@thetgfc.com", "phone": "727-657-0683"},
    "Gary Goldberger": {"email": "garygoldberger50@gmail.com", "phone": "612-619-6039"},
}

st.sidebar.markdown("---")
st.sidebar.markdown("**Prepared By**")
member_options = [""] + list(TEAM_MEMBERS.keys())
selected_member = st.sidebar.selectbox("Select team member", member_options, key="team_member")

if selected_member:
    member_info = TEAM_MEMBERS[selected_member]
    user_name = selected_member
    user_email = member_info["email"]
    user_phone = member_info["phone"]
else:
    user_name = ""
    user_email = ""
    user_phone = ""

prepared_by = {}
if user_name:
    prepared_by["name"] = user_name
if user_email:
    prepared_by["email"] = user_email
if user_phone:
    prepared_by["phone"] = user_phone

# ---------------------------------------------------------------------------
# Initialize session state
# ---------------------------------------------------------------------------
if "offer_edits" not in st.session_state:
    st.session_state.offer_edits = {}
if "offer_images" not in st.session_state:
    st.session_state.offer_images = {}
if "offer_specs" not in st.session_state:
    st.session_state.offer_specs = {}

# ---------------------------------------------------------------------------
# Load Master Sheet
# ---------------------------------------------------------------------------
st.header("Offer Sheet Builder")
st.caption("Powered by the TGFC Item Master Sheet (live from SharePoint)")

master = load_master_sheet(token)

if master.empty:
    st.warning("Could not load Item Master Sheet.")
    st.stop()

# --- Step 1: Select items ---
st.subheader("1. Select Items")

# Filter by category
cat_options = sorted(master["Category"].unique())
sel_cats = st.multiselect(
    "Filter by category", cat_options, default=[],
    key="offer_cat_filter",
)
if sel_cats:
    filtered = master[master["Category"].isin(sel_cats)].copy()
else:
    filtered = master.copy()

# Add Include checkbox column
filtered.insert(0, "Include", False)

# Create combined columns for display
filtered["Vendor / Brand"] = filtered.apply(
    lambda r: _vendor_brand(r.get("Vendor", ""), r.get("Brand", "")), axis=1
)
filtered["Ti/Hi"] = filtered.apply(
    lambda r: _ti_hi(r.get("Ti", ""), r.get("Hi", "")), axis=1
)

sel_display = filtered[[
    "Include", "Item Description", "Item #", "Vendor / Brand",
    "CSPK", "CSW (Net)", "Ti/Hi", "Category",
]].copy()
sel_display.columns = [
    "Include", "Description", "Item #", "Vendor / Brand",
    "Pack", "Net Weight", "Ti/Hi", "Category",
]

edited_sel = st.data_editor(
    sel_display,
    hide_index=True,
    use_container_width=True,
    key="master_selector",
    column_config={
        "Include": st.column_config.CheckboxColumn("Include", default=False),
    },
)

# Get selected items
selected_mask = edited_sel["Include"] == True
selected_descs = edited_sel[selected_mask]["Description"].tolist()

if not selected_descs:
    st.markdown("---")
    st.info("Check the 'Include' box above for items you want on the offer sheet.")
    st.stop()

st.markdown("---")
st.subheader(f"2. Set Pricing ({len(selected_descs)} items)")

# Build editable pricing table — only rebuild when selection changes
# so the data_editor preserves in-progress edits between reruns
_sel_key = tuple(sorted(selected_descs))
if st.session_state.get("_pricing_sel") != _sel_key:
    st.session_state._pricing_sel = _sel_key
    edit_rows = []
    for desc in selected_descs:
        m_row = master[master["Item Description"] == desc].iloc[0]
        prev = st.session_state.offer_edits.get(desc, {})
        edit_rows.append({
            "Description": desc,
            "Item #": m_row.get("Item #", ""),
            "Vendor / Brand": _vendor_brand(m_row.get("Vendor", ""), m_row.get("Brand", "")),
            "Pack": m_row.get("CSPK", ""),
            "Net Weight": m_row.get("CSW (Net)", ""),
            "Ti/Hi": _ti_hi(m_row.get("Ti", ""), m_row.get("Hi", "")),
            "Dating": prev.get("dating", ""),
            "Cases Avail": prev.get("cases_avail", ""),
            "Price / Lb": prev.get("price_per_lb", 0.0),
            "Price / Case": prev.get("price_per_case", 0.0),
            "Notes": prev.get("notes", ""),
        })
    st.session_state._pricing_df = pd.DataFrame(edit_rows)

edited = st.data_editor(
    st.session_state._pricing_df,
    hide_index=True,
    use_container_width=True,
    key="offer_pricing",
    column_config={
        "Description": st.column_config.TextColumn(disabled=True),
        "Item #": st.column_config.TextColumn(disabled=True),
        "Vendor / Brand": st.column_config.TextColumn(disabled=True),
        "Pack": st.column_config.TextColumn(disabled=True),
        "Net Weight": st.column_config.TextColumn(disabled=True),
        "Ti/Hi": st.column_config.TextColumn(disabled=True),
        "Dating": st.column_config.TextColumn(),
        "Cases Avail": st.column_config.TextColumn(),
        "Price / Lb": st.column_config.NumberColumn(format="$%.4f"),
        "Price / Case": st.column_config.NumberColumn(format="$%.2f"),
        "Notes": st.column_config.TextColumn(),
    },
)

# Save edits to session state (for save/load and export)
for _, row in edited.iterrows():
    st.session_state.offer_edits[row["Description"]] = {
        "dating": row["Dating"] if pd.notna(row["Dating"]) else "",
        "cases_avail": row["Cases Avail"] if pd.notna(row["Cases Avail"]) else "",
        "price_per_lb": float(row["Price / Lb"]) if pd.notna(row["Price / Lb"]) else 0.0,
        "price_per_case": float(row["Price / Case"]) if pd.notna(row["Price / Case"]) else 0.0,
        "notes": row["Notes"] if pd.notna(row["Notes"]) else "",
    }

# --- Image & Spec Sheet uploads ---
st.markdown("---")
st.subheader("3. Product Images & Spec Sheets")
st.caption("Images auto-load from Master Sheet links. Upload to override. Spec sheets embedded directly in the export.")

for desc in selected_descs:
    short_name = desc[:50] + "..." if len(desc) > 50 else desc
    m_row = master[master["Item Description"] == desc]
    ms_image_link = ""
    ms_spec_link = ""
    if len(m_row) > 0:
        ms_image_link = m_row.iloc[0].get("Photo Link", "")
        if ms_image_link in ("", "nan", "0"):
            ms_image_link = ""
        ms_spec_link = m_row.iloc[0].get("Spec Link", "")
        if ms_spec_link in ("", "nan", "0"):
            ms_spec_link = ""

    # Auto-expand if no image available
    has_any_image = (desc in st.session_state.offer_images) or (ms_image_link != "")
    with st.expander(f"{short_name}", expanded=not has_any_image):
        ic1, ic2 = st.columns(2)
        with ic1:
            st.markdown("**Product Image**")
            # Show current image status
            has_image = False
            if desc in st.session_state.offer_images:
                st.image(base64.b64decode(st.session_state.offer_images[desc]), width=150)
                st.caption("Uploaded image")
                has_image = True
            elif ms_image_link:
                fetched_b64 = fetch_image_as_base64(ms_image_link)
                if fetched_b64:
                    st.image(base64.b64decode(fetched_b64), width=150)
                    st.caption("From Master Sheet")
                    has_image = True
                else:
                    st.caption("Image link found but could not load")
            if not has_image:
                st.info("No image — upload one below")
            uploaded_img = st.file_uploader(
                "Upload image" if not has_image else "Replace image",
                type=["png", "jpg", "jpeg"],
                key=f"img_{desc}",
            )
            if uploaded_img:
                img_bytes = uploaded_img.read()
                st.session_state.offer_images[desc] = base64.b64encode(
                    img_bytes
                ).decode("utf-8")
                st.rerun()

        with ic2:
            st.markdown("**Spec Sheet**")
            uploaded_spec = st.file_uploader(
                "Drop spec sheet here",
                type=["pdf", "png", "jpg", "jpeg"],
                key=f"spec_{desc}",
            )
            if uploaded_spec:
                spec_bytes = uploaded_spec.read()
                st.session_state.offer_specs[desc] = {
                    "data": base64.b64encode(spec_bytes).decode("utf-8"),
                    "name": uploaded_spec.name,
                    "type": uploaded_spec.type,
                }
                st.success(f"Attached: {uploaded_spec.name}")
            elif desc in st.session_state.offer_specs:
                st.success(f"Attached: {st.session_state.offer_specs[desc]['name']}")
            elif ms_spec_link:
                fetched_spec = fetch_file_as_base64(ms_spec_link)
                if fetched_spec:
                    st.success(f"From Master Sheet: {fetched_spec.get('name', 'spec')}")
                else:
                    st.caption("Spec link found but could not load")

# --- Export ---
st.markdown("---")
st.subheader("4. Export")

# Build export items from master + edits
export_items = []
for _, row in edited.iterrows():
    desc = row["Description"]
    m_row = master[master["Item Description"] == desc]
    if len(m_row) > 0:
        m = m_row.iloc[0]
        item_num = m.get("Item #", "")
        pack = m.get("CSPK", "")
        case_wt = str(m.get("CSW (Net)", ""))
        if case_wt and case_wt != "0":
            case_wt += " lbs"
        vendor_brand = _vendor_brand(m.get("Vendor", ""), m.get("Brand", ""))
        ti_hi = _ti_hi(m.get("Ti", ""), m.get("Hi", ""))
        category = m.get("Category", "")
        spec_link = m.get("Spec Link", "")
        image_link = m.get("Photo Link", "")
    else:
        item_num = pack = case_wt = ""
        vendor_brand = ti_hi = category = ""
        spec_link = image_link = ""

    # Safely extract editable values (handle NaN from data_editor)
    dating_val = row["Dating"] if pd.notna(row["Dating"]) else ""
    cases_val = row["Cases Avail"] if pd.notna(row["Cases Avail"]) else ""
    plb = row["Price / Lb"] if pd.notna(row["Price / Lb"]) else 0.0
    pcs = row["Price / Case"] if pd.notna(row["Price / Case"]) else 0.0
    notes_val = row["Notes"] if pd.notna(row["Notes"]) else ""

    export_items.append({
        "item_desc": desc,
        "item_num": item_num,
        "category": category,
        "vendor_brand": vendor_brand,
        "pack_config": pack,
        "case_weight": case_wt,
        "ti_hi": ti_hi,
        "dating": str(dating_val),
        "cases_avail": str(cases_val),
        "price_per_lb": float(plb),
        "price_per_case": float(pcs),
        "spec_notes": str(notes_val),
        "spec_link": spec_link,
        "image_link": image_link,
    })

html_output = generate_offer_html(
    export_items,
    images=st.session_state.offer_images,
    specs=st.session_state.offer_specs,
    prepared_by=prepared_by,
)

# Preview
with st.expander("Preview Offer Sheet"):
    st.components.v1.html(html_output, height=800, scrolling=True)
    st.caption("Note: Spec sheet links open in the downloaded HTML file, not in this preview.")

# Download / Send buttons
dl1, dl2, dl3 = st.columns(3)
with dl1:
    st.download_button(
        label="Download HTML (for browser/print)",
        data=html_output,
        file_name=f"TGFC_Offer_Sheet_{date.today().strftime('%Y%m%d')}.html",
        mime="text/html",
    )
with dl2:
    with st.spinner("Building email (downloading images & specs)..."):
        eml_bytes = generate_offer_email(
            export_items,
            images=st.session_state.offer_images,
            specs=st.session_state.offer_specs,
            subject=f"TGFC Product Offer Sheet - {date.today().strftime('%m/%d/%Y')}",
            prepared_by=prepared_by,
        )
    st.download_button(
        label="Download Email (.eml)",
        data=eml_bytes,
        file_name=f"TGFC_Offer_Sheet_{date.today().strftime('%Y%m%d')}.eml",
        mime="message/rfc822",
    )
with dl3:
    if st.button("Send to Outlook Drafts", type="primary"):
        with st.spinner("Creating draft in Outlook..."):
            try:
                result = create_outlook_draft(
                    access_token=token,
                    items=export_items,
                    images=st.session_state.offer_images,
                    specs=st.session_state.offer_specs,
                    subject=f"TGFC Product Offer Sheet - {date.today().strftime('%m/%d/%Y')}",
                    prepared_by=prepared_by,
                )
                st.success("Draft created in Outlook!")
                web_link = result.get("webLink", "")
                if web_link:
                    st.markdown(
                        f'<a href="{web_link}" target="_blank">Open draft in Outlook</a>',
                        unsafe_allow_html=True,
                    )
            except Exception as e:
                st.error(f"Failed to create draft: {e}")
st.caption("The .eml file opens in Outlook/Apple Mail. 'Send to Outlook Drafts' creates a ready-to-send draft directly in your Outlook.")

# Save/Load
st.markdown("---")
with st.expander("Save / Load Offer Sheet"):
    save_name = st.text_input("Offer sheet name", value="default")
    save_col, load_col = st.columns(2)

    offers_dir = Path(__file__).parent / "offer_sheets"
    offers_dir.mkdir(exist_ok=True)

    with save_col:
        if st.button("Save Configuration"):
            config = {
                "edits": st.session_state.offer_edits,
                "selected": selected_descs,
            }
            save_path = offers_dir / f"{save_name}.json"
            save_path.write_text(json.dumps(config, indent=2, default=str))
            st.success(f"Saved to {save_name}.json")

    with load_col:
        saved_files = list(offers_dir.glob("*.json"))
        if saved_files:
            load_name = st.selectbox(
                "Load saved",
                [f.stem for f in saved_files],
                key="load_offer",
            )
            if st.button("Load Configuration"):
                load_path = offers_dir / f"{load_name}.json"
                config = json.loads(load_path.read_text())
                st.session_state.offer_edits = config.get("edits", {})
                st.session_state._pricing_sel = None  # force rebuild
                st.rerun()
