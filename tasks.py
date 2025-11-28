# tasks.py
import os
from pathlib import Path
from celery import Celery
from datetime import datetime
import traceback

# configure broker & result backend via REDIS_URL
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
celery_app = Celery("dgr_tasks", broker=REDIS_URL, backend=REDIS_URL)

# optional Celery config (tune as needed)
celery_app.conf.update(
    result_expires=3600,
    task_serializer="pickle",
    accept_content=["pickle", "json"],
    worker_max_tasks_per_child=200,  # helps avoid memory bloat
)


# Import app-specific helpers lazily to avoid import-time errors in docker build
def _import_helpers():
    # These must exist in your project
    from dgr_values import get_daily_series
    from dgr_connector import build_combined_report
    from cache_utils import cache_get_daily_series, invalidate_cache
    from app import USER_INPUTS_COLL  # if needed to update DB from tasks
    return dict(
        get_daily_series=get_daily_series,
        build_combined_report=build_combined_report,
        cache_get_daily_series=cache_get_daily_series,
        invalidate_cache=invalidate_cache,
        USER_INPUTS_COLL=USER_INPUTS_COLL
    )


@celery_app.task(bind=True)
def prewarm_cache_task(self, customer: str, end_date_str: str):
    """
    Pre-warm the cached daily-series for (customer, end_date_str).
    Calls the same loader used by get_daily_series via cache_utils.
    """
    try:
        helpers = _import_helpers()
        # loader that will be cached
        def loader():
            return helpers["get_daily_series"](customer, end_date_str)
        # use cache_get_daily_series to save to disk/redis per your cache_utils implementation
        helpers["cache_get_daily_series"](customer, end_date_str, loader_fn=loader)
        return {"ok": True, "customer": customer, "date": end_date_str}
    except Exception as exc:
        self.update_state(state="FAILURE", meta={"exc": str(exc), "trace": traceback.format_exc()})
        raise


@celery_app.task(bind=True)
def generate_excel_task(self, customer: str, start_iso: str, end_iso: str, out_dir: str = "/tmp"):
    """
    Background task to generate Excel using dgr_connector.build_combined_report or your
    app.download logic. This returns path to the generated file (or raises).
    """
    try:
        helpers = _import_helpers()
        # Use the helper that builds excel; adapt to your code
        # build_combined_report(collection, target_date_str, out_excel=None, n_from_end=10, keep_fields=None)
        # Here we will call build_combined_report for end_date only (you may want CSV/Excel for range)
        target_date_str = datetime.strptime(end_iso, "%Y-%m-%d").strftime("%d-%b-%Y")
        out_name = f"{customer}_DGR_{start_iso}_to_{end_iso}.xlsx"
        out_path = os.path.join(out_dir, out_name)

        # If you prefer your app.download-report logic that fills template, call that function instead.
        # Below: call your dgr_connector.build_combined_report as a fallback
        res = helpers["build_combined_report"](mongo_collection := customer, target_date_str=target_date_str, out_excel=out_path, write_csvs=False)
        # res includes "excel_path"
        excel_path = res.get("excel_path", out_path)
        return {"ok": True, "path": excel_path}
    except Exception as exc:
        self.update_state(state="FAILURE", meta={"exc": str(exc), "trace": traceback.format_exc()})
        raise


@celery_app.task(bind=True)
def invalidate_cache_task(self, customer: str, end_date_str: str):
    """
    Convenience task to invalidate cache (call after CRM approval)
    """
    try:
        helpers = _import_helpers()
        helpers["invalidate_cache"](customer, end_date_str)
        return {"ok": True}
    except Exception as exc:
        self.update_state(state="FAILURE", meta={"exc": str(exc), "trace": traceback.format_exc()})
        raise
