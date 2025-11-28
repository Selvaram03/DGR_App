# mongo_fetchers_pipeline.py
"""
Low-level Mongo fetch utilities that return pandas.DataFrame results.
"""
from pymongo import MongoClient
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Optional
import re
import os
import logging

logger = logging.getLogger(__name__)

MONGO_URI = "mongodb+srv://selvaram58_db_user:cFhijYBal60CGpAi@dgr-demo.dh1kxon.mongodb.net/"
MONGO_DB = "scada_db"

# Inverter column regex
INV_COL_REGEX = re.compile(r"daily[ _]?generation[ _]?inv\s*0*?(\d+)", flags=re.IGNORECASE)
TIMESTAMP_REGEX = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")

def _get_client():
    return MongoClient(MONGO_URI)

def _build_fetch_pipeline(start_dt: datetime, end_dt: datetime,
                          keep_fields: Optional[List[str]] = None):
    pipeline = [
        {"$match": {"$or": [{"ts": {"$exists": True}}, {"timestamp": {"$exists": True}}]}},
        {"$addFields": {
            "ts_norm": {
                "$switch": {
                    "branches": [
                        {"case": {"$eq": [{"$type": "$ts"}, "date"]}, "then": "$ts"},
                        {"case": {
                            "$and": [
                                {"$eq": [{"$type": "$timestamp"}, "string"]},
                                {"$regexMatch": {"input": "$timestamp", "regex": TIMESTAMP_REGEX.pattern}}
                            ]
                        }, "then": {"$dateFromString": {"dateString": "$timestamp", "format": "%Y-%m-%d %H:%M", "onError": None}}}
                    ],
                    "default": None
                }
            }
        }},
        {"$match": {"ts_norm": {"$ne": None}}},
        {"$match": {"ts_norm": {"$gte": start_dt, "$lt": end_dt}}},
    ]

    if keep_fields:
        proj = {f: 1 for f in keep_fields}
        proj.update({"ts_norm": 1, "_id": 1})
        pipeline.append({"$project": proj})

    return pipeline

def _run_agg_to_df(collection_name: str, pipeline, safety_limit: Optional[int] = None) -> pd.DataFrame:
    client = _get_client()
    try:
        coll = client[MONGO_DB][collection_name]
        raw = list(coll.aggregate(pipeline, allowDiskUse=True))
    finally:
        client.close()

    if not raw:
        return pd.DataFrame()

    df = pd.DataFrame(raw)

    if "ts_norm" in df.columns:
        df["ts_norm"] = pd.to_datetime(df["ts_norm"], errors="coerce")
        df = df.sort_values("ts_norm").reset_index(drop=True)
        if safety_limit:
            df = df.head(safety_limit).reset_index(drop=True)
    else:
        if "ts" in df.columns:
            df["ts"] = pd.to_datetime(df["ts"], errors="coerce")
            df = df.sort_values("ts").reset_index(drop=True)
            if safety_limit:
                df = df.head(safety_limit).reset_index(drop=True)
        elif "timestamp" in df.columns:
            df["timestamp"] = pd.to_datetime(df["timestamp"], format="%Y-%m-%d %H:%M", errors="coerce")
            df = df.sort_values("timestamp").reset_index(drop=True)
            if safety_limit:
                df = df.head(safety_limit).reset_index(drop=True)
        else:
            if safety_limit:
                df = df.head(safety_limit).reset_index(drop=True)

    return df

def fetch_daily(collection_name: str, day_str: str, keep_fields: Optional[List[str]] = None,
                safety_limit: int = 200_000) -> pd.DataFrame:
    day = datetime.strptime(day_str, "%d-%b-%Y")
    start_dt = datetime(day.year, day.month, day.day)
    end_dt = start_dt + timedelta(days=1)
    pipeline = _build_fetch_pipeline(start_dt, end_dt, keep_fields=keep_fields)
    return _run_agg_to_df(collection_name, pipeline, safety_limit=safety_limit)

def fetch_month_to_date(collection_name: str, target_date_str: str, keep_fields: Optional[List[str]] = None,
                        safety_limit: int = 500_000) -> pd.DataFrame:
    target = datetime.strptime(target_date_str, "%d-%b-%Y")
    start_dt = datetime(target.year, target.month, 1)
    end_dt = datetime(target.year, target.month, target.day) + timedelta(days=1)
    pipeline = _build_fetch_pipeline(start_dt, end_dt, keep_fields=keep_fields)
    return _run_agg_to_df(collection_name, pipeline, safety_limit=safety_limit)

def fetch_year_to_date(collection_name: str, target_date_str: str, keep_fields: Optional[List[str]] = None,
                      safety_limit: int = 1_000_000) -> pd.DataFrame:
    target = datetime.strptime(target_date_str, "%d-%b-%Y")
    start_dt = datetime(target.year, 1, 1)
    end_dt = datetime(target.year, target.month, target.day) + timedelta(days=1)
    pipeline = _build_fetch_pipeline(start_dt, end_dt, keep_fields=keep_fields)
    return _run_agg_to_df(collection_name, pipeline, safety_limit=safety_limit)

def detect_inverter_fields(collection_name: str, sample_size: int = 200) -> List[str]:
    client = _get_client()
    try:
        coll = client[MONGO_DB][collection_name]
        cursor = coll.find({}, projection=None).limit(sample_size)
        found = set()
        for doc in cursor:
            for k in doc.keys():
                if k == "_id":
                    continue
                if INV_COL_REGEX.search(k):
                    found.add(k)
        def _key(name):
            m = INV_COL_REGEX.search(name)
            if m:
                try:
                    return int(m.group(1))
                except Exception:
                    return float("inf")
            return float("inf")
        return sorted(list(found), key=_key)
    finally:
        client.close()
