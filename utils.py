"""Shared utility functions for parsing, categorizing, and formatting."""

import pandas as pd
from datetime import datetime, timedelta


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------

def parse_currency(val):
    """Parse currency string like '$1,234.56' or '(500)' to float."""
    if pd.isna(val) or val == "" or val is None:
        return 0.0
    s = str(val).strip()
    if s in ("", "-"):
        return 0.0
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    if s.startswith("-"):
        neg = True
        s = s[1:]
    s = s.replace("$", "").replace(",", "").strip()
    if s in ("", "-"):
        return 0.0
    try:
        v = float(s)
        return -v if neg else v
    except ValueError:
        return 0.0


def parse_pct(val):
    """Parse percentage string like '18.5%' to float (0.185)."""
    if pd.isna(val) or val == "" or val is None:
        return 0.0
    s = str(val).strip().replace("%", "")
    if s in ("", "-"):
        return 0.0
    neg = False
    if s.startswith("-") or s.startswith("("):
        neg = True
        s = s.replace("-", "").replace("(", "").replace(")", "")
    try:
        v = float(s) / 100.0
        return -v if neg else v
    except ValueError:
        return 0.0


def parse_date(val):
    """Parse date to datetime, handling datetime objects, strings, and Excel serial dates."""
    if val is None:
        return None
    if pd.isna(val):
        return None
    # Already a datetime or Timestamp - return as-is
    if isinstance(val, datetime):
        return val
    if isinstance(val, pd.Timestamp):
        return val.to_pydatetime()
    s = str(val).strip()
    if s in ("", "nan", "NaT"):
        return None
    # Known typo fix
    if s == "2/29/20224":
        s = "2/29/2024"
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    # Excel serial date
    try:
        n = int(float(s))
        if 40000 < n < 50000:
            return datetime(1899, 12, 30) + timedelta(days=n)
    except (ValueError, TypeError):
        pass
    return None


# ---------------------------------------------------------------------------
# Product categorization
# ---------------------------------------------------------------------------

def categorize_product(desc):
    """Categorize an item description into a product category."""
    d = str(desc).upper()
    if "MSC" in d or ("20%" in d and "DOWN" in d):
        return "MSC 20% Down"
    if any(x in d for x in ("GROUND TURKEY", "GRND TURKEY", "GRD TURKEY", "GRND TKY")):
        return "Ground Turkey"
    if ("JD" in d or "JIMMY DEAN" in d) and ("SAUSAGE" in d or "TURKEY" in d):
        return "JD Turkey Sausage"
    if "TURKEY" in d and "BACON" in d:
        return "JD Turkey Sausage"
    if "TURKEY" in d and any(x in d for x in ("EP", "DELI", "BF ", "HR ", "OR ", "BREAST", "PCS", "SLICED", "SMOKED", "OVEN")):
        return "Turkey EPs"
    if any(x in d for x in ("NUGGET", "FILET", "FILLET", "TENDER")):
        return "Chicken Products"
    if "CHICKEN" in d and "LEG" in d:
        return "Chicken Leg 1/4s"
    if "CHICKEN" in d:
        return "Chicken Products"
    if "PHILLY" in d and ("BEST" in d or "SLICE" in d):
        return "Philly's Best Slices"
    if "PHILLY" in d or ("MARINATED" in d and "STEAK" in d):
        return "Marinated Philly Steak"
    if "ROAST BEEF" in d or "RSTBF" in d:
        return "Roast Beef EPs"
    if "TACO" in d:
        return "Taco Meat"
    if "BREADED" in d:
        return "Tyson Breaded"
    if "COOKIE" in d:
        return "MD Cookies"
    if any(x in d for x in ("MEATLOAF", "SLIDER", "MEAT LOAF")):
        return "Specialty"
    if "TURKEY" in d:
        return "Turkey EPs"
    if "STEAK" in d or "BEEF" in d:
        return "Beef/Steak"
    return "Other"


# ---------------------------------------------------------------------------
# Display formatting
# ---------------------------------------------------------------------------

def format_currency(val):
    """Format number as currency string."""
    if val < 0:
        return f"-${abs(val):,.0f}"
    return f"${val:,.0f}"


def format_currency_detail(val):
    """Format number as currency with cents."""
    if val < 0:
        return f"-${abs(val):,.2f}"
    return f"${val:,.2f}"


def format_pct(val):
    """Format decimal as percentage string."""
    return f"{val:.1%}"


def format_number(val):
    """Format number with commas."""
    return f"{val:,.0f}"
