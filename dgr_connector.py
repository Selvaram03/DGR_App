# dgr_connector.py
"""
Post-processing utilities for DGR generation rows.
"""
from typing import Optional, List, Dict, Any
import pandas as pd
from datetime import datetime
import re

import mongo_connector
from config import TMD_INVERTER_COLS

TOTAL_COL = "Total_Daily_Generation"
_INV_REGEX = re.compile(r"daily[ _]?generation[ _]?inv\s*0*?(\d+)", flags=re.IGNORECASE)
IRR_REGEX = re.compile(
    r"\b(?:ghi|dni|dhi|Irradiat(?:ion|e)?|irr|Solar[_\s-]*Irradiat|Solar[_\s-]*irradiance|pv[_\s-]*irr)\b",
    flags=re.IGNORECASE
)

def _ensure_ts_col(df: pd.DataFrame, preferred=("ts_norm", "ts")) -> str:
    for c in preferred:
        if c in df.columns:
            return c
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            return c
    raise ValueError("No datetime-like column found. Expected 'ts_norm' or 'ts'.")

def _detect_inverter_cols_from_df(df: pd.DataFrame) -> List[str]:
    found = []
    for c in df.columns:
        m = _INV_REGEX.search(c)
        if m:
            try:
                idx = int(m.group(1))
            except Exception:
                idx = 9999
            found.append((idx, c))
    found_sorted = [c for _, c in sorted(found, key=lambda x: x[0])]
    return found_sorted

def extract_generation_per_day(df: pd.DataFrame, n_from_end: int = 10, ts_col: Optional[str] = None) -> pd.DataFrame:
    if df is None:
        return pd.DataFrame()
    if df.empty:
        return pd.DataFrame(columns=df.columns)

    d = df.copy()
    ts_col = ts_col or _ensure_ts_col(d)
    d[ts_col] = pd.to_datetime(d[ts_col], errors="coerce")
    d = d.dropna(subset=[ts_col])
    if d.empty:
        return pd.DataFrame(columns=df.columns)

    d["__day"] = d[ts_col].dt.date
    d = d.sort_values(ts_col)
    selected = []
    for _, grp in d.groupby("__day", sort=True):
        grp = grp.sort_values(ts_col)
        if len(grp) >= n_from_end:
            selected.append(grp.iloc[-n_from_end])
        else:
            selected.append(grp.iloc[-1])
    res = pd.DataFrame(selected).reset_index(drop=True)
    if "__day" in res.columns:
        res = res.drop(columns="__day")
    return res

def _inverter_cols_for_customer(df: pd.DataFrame, collection_or_customer: str) -> List[str]:
    coll = mongo_connector._resolve_collection(collection_or_customer) if hasattr(mongo_connector, "_resolve_collection") else collection_or_customer
    cols = list(df.columns)
    if collection_or_customer == "TMD" or coll == "TMD":
        return [c for c in TMD_INVERTER_COLS if c in cols]
    if collection_or_customer in ("BEL1", "BEL2") or coll in ("BEL1", "BEL2"):
        return [c for c in cols if "Meter_Generation" in c]
    if collection_or_customer == "PGCIL" or coll == "PGCIL":
        if "Total_Daily_Generation" in cols:
            return ["Total_Daily_Generation"]
        for cand in ["Total_Generation", "TotalDailyGeneration", "Total"]:
            if cand in cols:
                return [cand]
        return []
    invs = _detect_inverter_cols_from_df(df)
    if invs:
        return invs
    fallback = [c for c in cols if "generation" in c.lower()]
    return fallback

def compute_total_generation(df: pd.DataFrame, inv_cols: Optional[List[str]] = None, total_col: str = TOTAL_COL,
                             collection_or_customer: Optional[str] = None) -> pd.DataFrame:
    if df is None or df.empty:
        return df if df is not None else pd.DataFrame()

    d = df.copy()
    if inv_cols is None:
        inv_cols = _inverter_cols_for_customer(d, collection_or_customer or "")

    for c in inv_cols:
        if c in d.columns:
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0.0)

    present = [c for c in inv_cols if c in d.columns]
    if present:
        d[total_col] = d[present].sum(axis=1)
    else:
        if total_col in d.columns:
            d[total_col] = pd.to_numeric(d[total_col], errors="coerce").fillna(0.0)
        else:
            d[total_col] = 0.0
    return d

def generate_daily_csv(collection_or_customer: str, day_str: str, out_path: Optional[str] = None,
                       n_from_end: int = 10, keep_fields: Optional[List[str]] = None) -> str:
    raw = mongo_connector.fetch_daily(collection_or_customer, day_str, keep_fields=keep_fields)
    per_day = extract_generation_per_day(raw, n_from_end=n_from_end)
    per_day = compute_total_generation(per_day, collection_or_customer=collection_or_customer)
    out_path = out_path or f"generation_daily_{day_str}.csv"
    per_day.to_csv(out_path, index=False)
    print(f"[SAVED] {out_path} rows: {len(per_day)}")
    return out_path

def generate_mtd_csv(collection_or_customer: str, target_date_str: str, out_path: Optional[str] = None,
                     n_from_end: int = 10, keep_fields: Optional[List[str]] = None) -> str:
    raw = mongo_connector.fetch_month_to_date(collection_or_customer, target_date_str, keep_fields=keep_fields)
    per_day = extract_generation_per_day(raw, n_from_end=n_from_end)
    per_day = compute_total_generation(per_day, collection_or_customer=collection_or_customer)
    out_path = out_path or f"generation_mtd_{datetime.strptime(target_date_str, '%d-%b-%Y').strftime('%b-%Y')}.csv"
    per_day.to_csv(out_path, index=False)
    print(f"[SAVED] {out_path} rows: {len(per_day)}")
    return out_path

def generate_ytd_csv(collection_or_customer: str, target_date_str: str, out_path: Optional[str] = None,
                     n_from_end: int = 10, keep_fields: Optional[List[str]] = None) -> str:
    raw = mongo_connector.fetch_year_to_date(collection_or_customer, target_date_str, keep_fields=keep_fields)
    per_day = extract_generation_per_day(raw, n_from_end=n_from_end)
    per_day = compute_total_generation(per_day, collection_or_customer=collection_or_customer)
    out_path = out_path or f"generation_ytd_{datetime.strptime(target_date_str, '%d-%b-%Y').strftime('%Y')}.csv"
    per_day.to_csv(out_path, index=False)
    print(f"[SAVED] {out_path} rows: {len(per_day)}")
    return out_path

def build_combined_report(collection_or_customer: str, target_date_str: str, out_excel: Optional[str] = None,
                          n_from_end: int = 10, keep_fields: Optional[List[str]] = None,
                          write_csvs: bool = False) -> Dict[str, Any]:
    daily_raw = mongo_connector.fetch_daily(collection_or_customer, target_date_str, keep_fields=keep_fields)
    mtd_raw = mongo_connector.fetch_month_to_date(collection_or_customer, target_date_str, keep_fields=keep_fields)
    ytd_raw = mongo_connector.fetch_year_to_date(collection_or_customer, target_date_str, keep_fields=keep_fields)

    daily_df = extract_generation_per_day(daily_raw, n_from_end=n_from_end)
    daily_df = compute_total_generation(daily_df, collection_or_customer=collection_or_customer)

    mtd_df = extract_generation_per_day(mtd_raw, n_from_end=n_from_end)
    mtd_df = compute_total_generation(mtd_df, collection_or_customer=collection_or_customer)

    ytd_df = extract_generation_per_day(ytd_raw, n_from_end=n_from_end)
    ytd_df = compute_total_generation(ytd_df, collection_or_customer=collection_or_customer)

    daily_val = float(daily_df[TOTAL_COL].iloc[0]) if (not daily_df.empty and TOTAL_COL in daily_df.columns) else 0.0
    mtd_val = float(mtd_df[TOTAL_COL].sum()) if (not mtd_df.empty and TOTAL_COL in mtd_df.columns) else 0.0
    ytd_val = float(ytd_df[TOTAL_COL].sum()) if (not ytd_df.empty and TOTAL_COL in ytd_df.columns) else 0.0

    summary = {
        "collection_or_customer": collection_or_customer,
        "requested_date": target_date_str,
        "n_from_end": n_from_end,
        "daily_value_kwh": daily_val,
        "mtd_value_kwh": mtd_val,
        "ytd_value_kwh": ytd_val,
        "daily_rows": len(daily_df),
        "mtd_rows": len(mtd_df),
        "ytd_rows": len(ytd_df),
    }

    out_excel = out_excel or f"generation_report_{collection_or_customer}_{target_date_str}.xlsx"
    with pd.ExcelWriter(out_excel, engine="openpyxl") as writer:
        pd.DataFrame([summary]).to_excel(writer, sheet_name="Summary", index=False)
        for df, name in ((daily_df, "Daily"), (mtd_df, "MTD"), (ytd_df, "YTD")):
            if df is None or df.empty:
                pd.DataFrame().to_excel(writer, sheet_name=name, index=False)
            else:
                df.to_excel(writer, sheet_name=name, index=False)

    if write_csvs:
        base = __import__("os").path.splitext(out_excel)[0]
        generate_daily_csv(collection_or_customer, target_date_str, out_path=base + "_daily.csv", n_from_end=n_from_end, keep_fields=keep_fields)
        generate_mtd_csv(collection_or_customer, target_date_str, out_path=base + "_mtd.csv", n_from_end=n_from_end, keep_fields=keep_fields)
        generate_ytd_csv(collection_or_customer, target_date_str, out_path=base + "_ytd.csv", n_from_end=n_from_end, keep_fields=keep_fields)

    print(f"[EXCEL SAVED] {out_excel}")
    return {
        "summary": summary,
        "daily_df": daily_df,
        "mtd_df": mtd_df,
        "ytd_df": ytd_df,
        "excel_path": out_excel
    }

def _detect_irradiation_cols_from_df(df: pd.DataFrame) -> List[str]:
    """
    Return prioritized irradiation-like column names found in df.
    Does not change Mongo pipeline — just inspects the DataFrame columns.
    """
    if df is None or df.empty:
        return []
    found = [c for c in df.columns if IRR_REGEX.search(c)]
    priority = ["Irradiation", "Solar",]
    def prio_key(name):
        lname = name.lower()
        for i, tok in enumerate(priority):
            if tok in lname:
                return i
        return len(priority)
    return sorted(found, key=prio_key)

# paste/replace into dgr_connector.py (overwrite existing function)
def get_irradiation_value_by_range(
    collection_or_customer: str,
    target_date_str: str,
    range_type: str = "daily",   # "daily", "mtd", or "ytd"
    field: Optional[str] = None, # explicit field name if you want to force a specific column
    n_from_end: int = 10,        # same n_from_end used by extract_generation_per_day
    keep_fields: Optional[List[str]] = None
) -> Optional[float]:
    """
    Robust: fetch the range, apply extract_generation_per_day, and return a single numeric irradiation value
    for the final day. Returns float or None.
    """
    fetch_map = {
        "daily": mongo_connector.fetch_daily,
        "mtd": mongo_connector.fetch_month_to_date,
        "ytd": mongo_connector.fetch_year_to_date
    }
    if range_type not in fetch_map:
        raise ValueError("range_type must be one of 'daily', 'mtd', 'ytd'")

    fetch_fn = fetch_map[range_type]
    raw = fetch_fn(collection_or_customer, target_date_str, keep_fields=keep_fields)

    if raw is None or raw.empty:
        return None

    # build per-day rows same as other logic
    per_day = extract_generation_per_day(raw, n_from_end=n_from_end)
    if per_day is None or per_day.empty:
        return None

    # helper: detect irr-like columns in per_day
    def _detect_local_irr_cols(df: pd.DataFrame) -> List[str]:
        if df is None or df.empty:
            return []
        found = [c for c in df.columns if IRR_REGEX.search(c)]
        # priority order
        priority = ["ghi", "dni", "dhi", "irradiation", "irradiance", "irr", "solar", "pv"]
        def prio_key(name):
            lname = name.lower()
            for i, tok in enumerate(priority):
                if tok in lname:
                    return i
            return len(priority)
        return sorted(found, key=prio_key)

    # decide candidate columns
    candidates = []
    if field:
        if field in per_day.columns:
            candidates = [field]
        else:
            # explicit field requested but not present -> return None (do not refetch)
            return None
    else:
        candidates = _detect_local_irr_cols(per_day)

    if not candidates:
        return None

    # final day is last row in per_day (extract_generation_per_day returns one row per day)
    try:
        last_row = per_day.iloc[-1]
    except Exception:
        return None

    # try candidates in order, return first valid numeric
    for c in candidates:
        if c not in per_day.columns:
            continue
        raw_val = last_row.get(c, None)
        if raw_val is None:
            continue
        # convert to numeric
        num = pd.to_numeric(raw_val, errors="coerce")
        if pd.isna(num):
            continue
        try:
            return float(num)
        except Exception:
            continue

    # nothing usable found
    return None
