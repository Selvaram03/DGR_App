"""
Robust deletion script for string timestamps in MongoDB.
Handles formats including:
 - YYYY-MM-DD HH:MM
 - YYYY-MM-DD HH:MM:SS
 - YYYY-MM-DD HH:MM:SS.%f
 - YYYY-MM-DDTHH:MM(:SS)?
 - DD-MM-YYYY ...
 - HH:MM  (time-only) -> behavior controlled by ASSUME_TIME_ONLY
"""

from pymongo import MongoClient
from datetime import datetime
import traceback

# ---------------- CONFIG ----------------
MONGO_URI = "mongodb+srv://selvaram58_db_user:cFhijYBal60CGpAi@dgr-demo.dh1kxon.mongodb.net/"
DB_NAME = "scada_db"
DATE_FIELD = "timestamp"

# Cutoff - delete documents with parsed timestamp <= this datetime
CUTOFF_DATE = datetime(2025, 10, 31, 23, 59, 0)

# Policy for time-only strings like "16:52"
# Options:
#   None      -> skip time-only (safe default)
#   "cutoff"  -> assume date part = cutoff date (so 16:52 -> 2025-10-31 16:52)
#   "today"   -> assume date part = today's date
#   "fixed"   -> use FIXED_DATE below (format 'YYYY-MM-DD')
ASSUME_TIME_ONLY = None
FIXED_DATE = "2025-10-01"  # used if ASSUME_TIME_ONLY == "fixed"
# ----------------------------------------

# Common formats to try (order matters: more specific first)
FORMATS = [
    "%Y-%m-%d %H:%M:%S.%f",  # microseconds
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%d-%m-%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%H:%M:%S",   # time-only with seconds
    "%H:%M"       # time-only without seconds
]


def parse_date_with_policy(date_str):
    """Try parsing date_str with known FORMATS. For time-only apply policy."""
    date_str = date_str.strip()
    # Try full formats first
    for fmt in FORMATS:
        try:
            # time-only formats are at end of FORMATS list
            dt = datetime.strptime(date_str, fmt)
            # If parsed result has year 1900 (time-only parsed), handle by policy
            if dt.year == 1900:
                # It's a time-only parse result
                if ASSUME_TIME_ONLY is None:
                    return None  # ambiguous — skip by default
                elif ASSUME_TIME_ONLY == "cutoff":
                    return datetime(CUTOFF_DATE.year, CUTOFF_DATE.month, CUTOFF_DATE.day,
                                    dt.hour, dt.minute, dt.second, dt.microsecond)
                elif ASSUME_TIME_ONLY == "today":
                    today = datetime.now()
                    return datetime(today.year, today.month, today.day,
                                    dt.hour, dt.minute, dt.second, dt.microsecond)
                elif ASSUME_TIME_ONLY == "fixed":
                    try:
                        y, m, d = map(int, FIXED_DATE.split("-"))
                        return datetime(y, m, d, dt.hour, dt.minute, dt.second, dt.microsecond)
                    except Exception:
                        return None
                else:
                    return None
            else:
                return dt
        except Exception:
            continue
    return None  # couldn't parse any known format


def main():
    client = MongoClient(MONGO_URI)
    db = client[DB_NAME]

    collections = db.list_collection_names()
    print(f"Collections found: {collections}")

    total_deleted = 0
    for coll_name in collections:
        coll = db[coll_name]
        print(f"\n--- Processing collection: {coll_name} ---")

        delete_count = 0
        skipped_count = 0
        invalid_examples = []

        cursor = coll.find({}, {DATE_FIELD: 1})  # projection to reduce network load
        for doc in cursor:
            ts_str = doc.get(DATE_FIELD)
            if not ts_str:
                skipped_count += 1
                continue

            try:
                parsed = parse_date_with_policy(str(ts_str))
                if parsed is None:
                    # couldn't parse (or skipped by policy)
                    skipped_count += 1
                    if len(invalid_examples) < 8:
                        invalid_examples.append(str(ts_str))
                    continue

                if parsed <= CUTOFF_DATE:
                    res = coll.delete_one({"_id": doc["_id"]})
                    if res.deleted_count:
                        delete_count += 1

            except Exception as e:
                # protect loop from unexpected errors; log first few
                skipped_count += 1
                if len(invalid_examples) < 8:
                    invalid_examples.append(f"{ts_str} (error: {e})")
                # don't raise — continue to next doc

        print(f"Deleted {delete_count} documents from '{coll_name}'")
        if skipped_count:
            print(f"Skipped {skipped_count} documents (unparsed or missing '{DATE_FIELD}'). Examples: {invalid_examples}")
        total_deleted += delete_count

    client.close()
    print(f"\n✔ Done. Total deleted across DB: {total_deleted}")


if __name__ == "__main__":
    main()
