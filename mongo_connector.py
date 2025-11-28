# mongo_connector.py
"""
Thin wrapper around mongo_fetchers_pipeline.py that resolves friendly customer names to collection names.
"""
from typing import List, Optional
import logging
import re

import pandas as pd

from config import CUSTOMER_TABLES

logger = logging.getLogger(__name__)

try:
    from mongo_fetchers_pipeline import (
        fetch_daily as _fetch_daily_pipeline,
        fetch_month_to_date as _fetch_month_pipeline,
        fetch_year_to_date as _fetch_year_pipeline,
        detect_inverter_fields as _detect_inverter_fields_from_db,
    )
except Exception as e:
    raise ImportError("mongo_fetchers_pipeline.py must be present and importable.") from e

_INV_REGEX = re.compile(r"daily[ _]?generation[ _]?inv\s*0*?(\d+)", flags=re.IGNORECASE)

def _resolve_collection(collection_or_customer: str) -> str:
    if not collection_or_customer:
        raise ValueError("collection_or_customer must be a non-empty string")
    return CUSTOMER_TABLES.get(collection_or_customer, collection_or_customer)

def fetch_daily(collection_or_customer: str, day_str: str, keep_fields: Optional[List[str]] = None,
                safety_limit: int = 200_000) -> pd.DataFrame:
    coll = _resolve_collection(collection_or_customer)
    try:
        df = _fetch_daily_pipeline(coll, day_str, keep_fields=keep_fields, safety_limit=safety_limit)
        return df
    except Exception as e:
        logger.exception("fetch_daily failed for %s @ %s", coll, day_str)
        raise

def fetch_month_to_date(collection_or_customer: str, target_date_str: str, keep_fields: Optional[List[str]] = None,
                        safety_limit: int = 500_000) -> pd.DataFrame:
    coll = _resolve_collection(collection_or_customer)
    try:
        df = _fetch_month_pipeline(coll, target_date_str, keep_fields=keep_fields, safety_limit=safety_limit)
        return df
    except Exception as e:
        logger.exception("fetch_month_to_date failed for %s @ %s", coll, target_date_str)
        raise

def fetch_year_to_date(collection_or_customer: str, target_date_str: str, keep_fields: Optional[List[str]] = None,
                       safety_limit: int = 1_000_000) -> pd.DataFrame:
    coll = _resolve_collection(collection_or_customer)
    try:
        df = _fetch_year_pipeline(coll, target_date_str, keep_fields=keep_fields, safety_limit=safety_limit)
        return df
    except Exception as e:
        logger.exception("fetch_year_to_date failed for %s @ %s", coll, target_date_str)
        raise

def detect_inverter_fields(collection_or_customer: str, sample_size: int = 200) -> List[str]:
    coll = _resolve_collection(collection_or_customer)
    try:
        invs = _detect_inverter_fields_from_db(coll, sample_size=sample_size)
        if invs:
            return invs
    except Exception:
        logger.debug("Pipeline inverter detector failed or absent, falling back to regex", exc_info=True)
    return []

def register_customer_table(customer_name: str, collection_name: str):
    if not customer_name or not collection_name:
        raise ValueError("customer_name and collection_name must be non-empty")
    CUSTOMER_TABLES[customer_name] = collection_name

def get_customer_table_map() -> dict:
    return dict(CUSTOMER_TABLES)
