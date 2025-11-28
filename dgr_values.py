# dgr_values.py
"""
Utilities to get scalar and per-day generation values.

Exports:

- get_generation_values(customer_or_collection, date_str, n_from_end=10)
    -> {'daily': float, 'mtd': float, 'ytd': float}

- get_summary_with_plf(customer_or_collection, date_str, n_from_end=10, plf_base_map=None)
    -> {'daily': float, 'mtd': float, 'ytd': float, 'plf_percent': float|None}

- get_daily_series(customer, end_date_str, n_from_end=10)
    -> DataFrame with columns: ['day', 'daily', 'mtd', 'ytd']
       where 'day' is a python date, and daily/mtd/ytd are floats.

Notes:
- date_str / end_date_str are in 'DD-Mon-YYYY' format (e.g. '19-Nov-2025')
- customer_or_collection can be a friendly customer name or raw Mongo collection;
  mongo_connector resolves via CUSTOMER_TABLES.
"""

from typing import Dict, Optional
from datetime import datetime
import pandas as pd

import dgr_connector
import mongo_connector
from config import PLF_BASE_KW, AC_CAPACITY_MW


def _ensure_total_column(df: pd.DataFrame, total_col: str = "Total_Daily_Generation") -> pd.DataFrame:
    """
    Ensure df has numeric Total_Daily_Generation. If missing, sum inverter-like or numeric columns.
    """
    if df is None or df.empty:
        return pd.DataFrame(columns=[total_col])

    if total_col in df.columns:
        df[total_col] = pd.to_numeric(df[total_col], errors="coerce").fillna(0.0)
        return df

    inv_cols = [c for c in df.columns if ('inv' in c.lower() and 'generation' in c.lower())]
    if not inv_cols:
        numeric_cols = [
            c for c in df.columns
            if pd.api.types.is_numeric_dtype(df[c])
            and c.lower() not in ("ts", "ts_norm", "timestamp", "_id")
        ]
        if numeric_cols:
            inv_cols = numeric_cols

    if not inv_cols:
        df[total_col] = 0.0
        return df

    for c in inv_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df[total_col] = df[inv_cols].sum(axis=1)
    return df


def get_generation_values(collection_or_customer: str, date_str: str, n_from_end: int = 10) -> Dict[str, float]:
    """
    Returns scalar DGR values for a given date:
        {'daily': float, 'mtd': float, 'ytd': float}

    - collection_or_customer: friendly name or raw collection
    - date_str: 'DD-Mon-YYYY'
    """
    out = {"daily": 0.0, "mtd": 0.0, "ytd": 0.0}
    try:
        daily_df = dgr_connector.extract_generation_per_day(
            mongo_connector.fetch_daily(collection_or_customer, date_str),
            n_from_end=n_from_end
        )
        mtd_df = dgr_connector.extract_generation_per_day(
            mongo_connector.fetch_month_to_date(collection_or_customer, date_str),
            n_from_end=n_from_end
        )
        ytd_df = dgr_connector.extract_generation_per_day(
            mongo_connector.fetch_year_to_date(collection_or_customer, date_str),
            n_from_end=n_from_end
        )

        daily_df = _ensure_total_column(daily_df)
        mtd_df = _ensure_total_column(mtd_df)
        ytd_df = _ensure_total_column(ytd_df)

        out["daily"] = float(daily_df["Total_Daily_Generation"].iloc[0]) \
            if not daily_df.empty and "Total_Daily_Generation" in daily_df.columns else 0.0
        out["mtd"] = float(mtd_df["Total_Daily_Generation"].sum()) \
            if not mtd_df.empty and "Total_Daily_Generation" in mtd_df.columns else 0.0
        out["ytd"] = float(ytd_df["Total_Daily_Generation"].sum()) \
            if not ytd_df.empty and "Total_Daily_Generation" in ytd_df.columns else 0.0

        out["daily"] = round(out["daily"], 2)
        out["mtd"] = round(out["mtd"], 2)
        out["ytd"] = round(out["ytd"], 2)
        return out
    except Exception:
        # fail safe
        return {"daily": 0.0, "mtd": 0.0, "ytd": 0.0}


def get_summary_with_plf(collection_or_customer: str, date_str: str, n_from_end: int = 10,
                         plf_base_map: Optional[dict] = None) -> Dict[str, Optional[float]]:
    """
    Returns summary scalar values + PLF%:
      {
        "daily": float,
        "mtd": float,
        "ytd": float,
        "plf_percent": float or None
      }

    PLF% is computed using:
        PLF = (daily_kWh / (base_kW * 24)) * 100

    base_kW is found from:
      - plf_base_map[customer] if provided and present
      - else PLF_BASE_KW[customer] from config
    """
    vals = get_generation_values(collection_or_customer, date_str, n_from_end=n_from_end)
    daily = float(vals.get("daily", 0.0))
    mtd = float(vals.get("mtd", 0.0))
    ytd = float(vals.get("ytd", 0.0))

    plf_percent = None
    base_kw = None

    if plf_base_map and collection_or_customer in plf_base_map:
        base_kw = plf_base_map.get(collection_or_customer)
    elif collection_or_customer in AC_CAPACITY_MW:
        base_kw = AC_CAPACITY_MW.get(collection_or_customer)

    if base_kw and base_kw > 0:
        try:
            plf_percent = round((daily / (base_kw * 24.0)) * 100.0, 2)
        except Exception:
            plf_percent = None

    return {
        "daily": round(daily, 2),
        "mtd": round(mtd, 2),
        "ytd": round(ytd, 2),
        "plf_percent": plf_percent
    }


def get_daily_series(customer: str, end_date_str: str, n_from_end: int = 10) -> pd.DataFrame:
    """
    High-performance helper:

    - Does ONE Mongo fetch: Year-To-Date for the given customer and end_date.
    - Compresses raw rows to ONE row per day (using nth-from-end logic).
    - Computes per-day total generation, MTD and YTD in pandas.

    Args:
        customer: friendly name or collection name (mongo_connector resolves it).
        end_date_str: 'DD-Mon-YYYY' (e.g. '19-Nov-2025')
        n_from_end: nth-from-end record per day.

    Returns:
        pandas.DataFrame with columns:
          ['day', 'daily', 'mtd', 'ytd']
        - 'day' is a Python date (not datetime)
        - 'daily'  = Total_Daily_Generation for that day
        - 'mtd'    = cumulative sum within that month
        - 'ytd'    = cumulative sum from Jan 1 to that day
    """
    # 1) Fetch YTD raw data ONCE
    raw_ytd = mongo_connector.fetch_year_to_date(customer, end_date_str, keep_fields=None)

    if raw_ytd is None or raw_ytd.empty:
        return pd.DataFrame(columns=["day", "daily", "mtd", "ytd"])

    # 2) compress to single row per day (uses nth-from-end)
    per_day = dgr_connector.extract_generation_per_day(raw_ytd, n_from_end=n_from_end)

    # 3) compute Total_Daily_Generation using per-customer inverter logic
    per_day = dgr_connector.compute_total_generation(per_day, collection_or_customer=customer)

    if per_day.empty or "Total_Daily_Generation" not in per_day.columns:
        return pd.DataFrame(columns=["day", "daily", "mtd", "ytd"])

    # 4) ensure we have a timestamp column
    ts_col = "ts_norm" if "ts_norm" in per_day.columns else "ts"
    if ts_col not in per_day.columns:
        # no timestamp, cannot compute day; bail out
        return pd.DataFrame(columns=["day", "daily", "mtd", "ytd"])

    per_day[ts_col] = pd.to_datetime(per_day[ts_col], errors="coerce")
    per_day = per_day.dropna(subset=[ts_col])
    if per_day.empty:
        return pd.DataFrame(columns=["day", "daily", "mtd", "ytd"])

    # 5) create date column
    per_day["day"] = per_day[ts_col].dt.date
    per_day = per_day.sort_values("day")

    # 6) daily = Total_Daily_Generation
    per_day["daily"] = per_day["Total_Daily_Generation"].astype(float)

    # 7) mtd: cumulative within each (year, month)
    per_day["mtd"] = per_day.groupby(
        per_day["day"].map(lambda d: (d.year, d.month))
    )["daily"].cumsum()

    # 8) ytd: cumulative from Jan 1
    per_day["ytd"] = per_day["daily"].cumsum()

    return per_day[["day", "daily", "mtd", "ytd"]]
