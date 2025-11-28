# app.py  (Complete - template-aware, preserves xlsm, inserts logo, returns binary)
import os
import io
import tempfile
from datetime import datetime, timedelta, date
from pathlib import Path
import flask

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, jsonify, send_file, flash, current_app
)
import openpyxl
import pymongo

from pdf_utils import excel_to_pdf_soffice
# config should define AC_CAPACITY_MW, DC_CAPACITY_MW, EXCEL_TEMPLATE_PATH (optional), PLF_BASE_KW
from config import AC_CAPACITY_MW, DC_CAPACITY_MW, EXCEL_TEMPLATE_PATH, PLF_BASE_KW
import mongo_connector
from dgr_values import get_daily_series
from openpyxl.styles import Border, Side, Alignment, Font
from openpyxl.utils import get_column_letter
from dgr_connector import get_irradiation_value_by_range

# image helper
from openpyxl.drawing.image import Image as XLImage

# fallback template path (uploaded by you)
FALLBACK_TEMPLATE_PATH = Path("excel_templates/Energy report template.xlsx")

# path to PNG logo to insert when template drawings are lost (convert your SVG -> PNG)
TEMPLATE_LOGO_PNG = Path("static/enrich_logo.png")

# -----------------------
# Simple user store (demo)
# -----------------------
USERS = {
    "admin": {"pw": "adminpass", "role": "admin"},
    "om": {"pw": "ompass", "role": "om"},
    "crm": {"pw": "crmpass", "role": "crm"}
}

# -----------------------
# Mongo for OM inputs
# -----------------------
MONGO_URI = os.environ.get("MONGO_URI", "mongodb+srv://selvaram58_db_user:cFhijYBal60CGpAi@dgr-demo.dh1kxon.mongodb.net/")
MONGO_DB = os.environ.get("MONGO_DB", "scada_db")

client = pymongo.MongoClient(MONGO_URI)
db = client[MONGO_DB]
USER_INPUTS_COLL = db["dgr_user_inputs"]

# -----------------------
# Flask app
# -----------------------
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "Enscada@2025")

# -----------------------
# Helpers
# -----------------------
def login_required(role=None):
    def wrapper(f):
        from functools import wraps

        @wraps(f)
        def inner(*args, **kwargs):
            if "user" not in session:
                return redirect(url_for("login"))
            if role and session.get("role") not in (role, "admin"):
                return "Forbidden", 403
            return f(*args, **kwargs)

        return inner

    return wrapper


def minutes_from_hhmm(hhmm: str) -> int:
    try:
        hh, mm = hhmm.split(":")
        return int(hh) * 60 + int(mm)
    except Exception:
        return 0


def hhmm_from_minutes(minutes: int) -> str:
    m = int(round(minutes))
    hh = m // 60
    mm = m % 60
    return f"{hh:02d}:{mm:02d}"


# -----------------------
# PLF helpers (customer-aware)
# -----------------------
def get_base_kw(customer: str) -> float:
    """
    Return the PLF base in kW for a customer.

    Priority:
      1) If PLF_BASE_KW contains customer -> use it. If value < 1000 assume it's given in MW (convert).
      2) Else if AC_CAPACITY_MW contains customer -> ac_mw * 1000
      3) Otherwise return 0.0
    """
    try:
        # prefer PLF_BASE_KW mapping
        base = AC_CAPACITY_MW.get(customer)
        if base is not None:
            try:
                base_val = float(base)
                if base_val >= 1000:
                    return base_val
                else:
                    return base_val * 1000.0
            except Exception:
                pass

        ac = AC_CAPACITY_MW.get(customer, 0.0)
        if ac:
            return float(ac) * 1000.0
    except Exception:
        pass
    return 0.0

def compute_plf_for_customer(daily_kwh: float, customer: str) -> float:
    try:
        base_kw = get_base_kw(customer)
        denom = base_kw * 24.0
        if denom <= 0:
            return 0.0
        return round((daily_kwh / denom) * 100.0, 2)
    except Exception:
        return 0.0


def compute_monthly_plf_for_customer(monthly_kwh: float, customer: str) -> float:
    try:
        base_kw = get_base_kw(customer)
        denom = base_kw * 24.0 * 30.0
        if denom <= 0:
            return 0.0
        return round((monthly_kwh / denom) * 100.0, 2)
    except Exception:
        return 0.0


def compute_yearly_plf_for_customer(yearly_kwh: float, customer: str) -> float:
    try:
        base_kw = get_base_kw(customer)
        denom = base_kw * 24.0 * 365.0
        if denom <= 0:
            return 0.0
        return round((yearly_kwh / denom) * 100.0, 2)
    except Exception:
        return 0.0


# -----------------------
# Auth routes
# -----------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    username = request.form.get("username")
    pw = request.form.get("password")
    if username in USERS and USERS[username]["pw"] == pw:
        session["user"] = username
        session["role"] = USERS[username]["role"]
        return redirect(url_for("dashboard"))

    flash("Invalid credentials")
    return redirect(url_for("login"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# -----------------------
# Dashboard
# -----------------------
@app.route("/")
@login_required()
def dashboard():
    role = session.get("role")
    customers = list(mongo_connector.get_customer_table_map().keys())
    yesterday = date.today() - timedelta(days=1)
    return render_template("dashboard.html", role=role, customers=customers,
                           today=date.today(), yesterday=yesterday)


# -----------------------
# OM page
# -----------------------
@app.route("/om", methods=["GET"])
@login_required(role="om")
def om_page():
    customers = list(mongo_connector.get_customer_table_map().keys())
    return render_template("om_input.html", customers=customers, date=date)


# -----------------------
# KPI APIs (unchanged)
# -----------------------
@app.route("/api/get-kpis", methods=["POST"])
@login_required()
def api_get_kpis():
    payload = request.json or {}
    customer = payload.get("customer")
    start_iso = payload.get("start_date")
    end_iso = payload.get("end_date") or start_iso

    if not customer or not start_iso:
        return jsonify({"error": "customer and start_date required"}), 400

    try:
        start_dt = datetime.strptime(start_iso, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_iso, "%Y-%m-%d").date()
    except Exception:
        return jsonify({"error": "invalid date format"}), 400

    end_str_dgr = end_dt.strftime("%d-%b-%Y")
    series_df = get_daily_series(customer, end_str_dgr, n_from_end=30)

    if series_df.empty:
        return jsonify({"rows": [], "ac": AC_CAPACITY_MW.get(customer, 0.0), "dc": DC_CAPACITY_MW.get(customer, 0.0)})

    mask = (series_df["day"] >= start_dt) & (series_df["day"] <= end_dt)
    sub = series_df.loc[mask].copy()

    if sub.empty:
        return jsonify({"rows": [], "ac": AC_CAPACITY_MW.get(customer, 0.0), "dc": DC_CAPACITY_MW.get(customer, 0.0)})

    ac = AC_CAPACITY_MW.get(customer, 0.0)
    dc = DC_CAPACITY_MW.get(customer, 0.0)

    irr_val = get_irradiation_value_by_range(customer, end_str_dgr, range_type="daily", n_from_end=10)
    irr_rounded = round(irr_val, 2) if irr_val is not None else None

    rows = []
    for _, row in sub.iterrows():
        daily = float(row.get("daily", 0.0))
        mtd = float(row.get("mtd", 0.0))
        ytd = float(row.get("ytd", 0.0))
        plf = compute_plf_for_customer(daily, customer) if get_base_kw(customer) > 0 else None

        rows.append({
            "date": row["day"].strftime("%Y-%m-%d"),
            "daily": round(daily, 2),
            "mtd": round(mtd, 2),
            "ytd": round(ytd, 2),
            "plf": plf,
            "irradiation": irr_rounded
        })

    return jsonify({"rows": rows, "ac": ac, "dc": dc})


@app.route("/api/get-all-kpis", methods=["POST"])
@login_required()
def api_get_all_kpis():
    payload = request.json or {}
    start_iso = payload.get("start_date")
    end_iso = payload.get("end_date") or start_iso

    if not start_iso:
        return jsonify({"error": "start_date required"}), 400

    try:
        start_dt = datetime.strptime(start_iso, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_iso, "%Y-%m-%d").date()
    except Exception:
        return jsonify({"error": "invalid date format"}), 400

    all_rows = []
    customers = list(mongo_connector.get_customer_table_map().keys())

    for cust in customers:
        end_str_dgr = end_dt.strftime("%d-%b-%Y")
        series_df = get_daily_series(cust, end_str_dgr, n_from_end=30)
        if series_df.empty:
            continue

        mask = (series_df["day"] >= start_dt) & (series_df["day"] <= end_dt)
        sub = series_df.loc[mask].copy()
        if sub.empty:
            continue

        ac = AC_CAPACITY_MW.get(cust, 0.0)
        dc = DC_CAPACITY_MW.get(cust, 0.0)
        for _, row in sub.iterrows():
            daily = float(row.get("daily", 0.0))
            mtd = float(row.get("mtd", 0.0))
            ytd = float(row.get("ytd", 0.0))
            plf = compute_plf_for_customer(daily, cust) if get_base_kw(cust) > 0 else None

            all_rows.append({
                "customer": cust,
                "date": row["day"].strftime("%Y-%m-%d"),
                "daily": round(daily, 2),
                "mtd": round(mtd, 2),
                "ytd": round(ytd, 2),
                "plf": plf,
                "ac": ac,
                "dc": dc
            })

    return jsonify({"rows": all_rows})


# -----------------------
# OM save / load / CRM approval routes (unchanged)
# -----------------------
@app.route("/api/save-om-input", methods=["POST"])
@login_required(role="om")
def api_save_om_input():
    payload = request.json or {}
    customer = payload.get("customer")
    date_iso = payload.get("date")
    gf = payload.get("gf", "00:00")
    fm = payload.get("fm", "00:00")
    sm = payload.get("sm", "00:00")
    um = payload.get("um", "00:00")
    weather = payload.get("weather", "")

    if not customer or not date_iso:
        return jsonify({"error": "customer and date required"}), 400

    try:
        _ = datetime.strptime(date_iso, "%Y-%m-%d").date()
    except Exception:
        return jsonify({"error": "invalid date format"}), 400

    doc = {
        "customer": customer,
        "date": date_iso,
        "gf_mins": minutes_from_hhmm(gf),
        "fm_mins": minutes_from_hhmm(fm),
        "sm_mins": minutes_from_hhmm(sm),
        "um_mins": minutes_from_hhmm(um),
        "gf_hhmm": gf,
        "fm_hhmm": fm,
        "sm_hhmm": sm,
        "um_hhmm": um,
        "weather": weather,
        "status": "pending",
        "modified_by": session.get("user"),
        "modified_at": datetime.now(),
        "approved_by": None,
        "approved_at": None
    }

    USER_INPUTS_COLL.update_one(
        {"customer": customer, "date": date_iso},
        {"$set": doc},
        upsert=True
    )
    return jsonify({"ok": True})


@app.route("/api/get-om-input", methods=["POST"])
@login_required(role="om")
def api_get_om_input():
    payload = request.json or {}
    customer = payload.get("customer")
    date_iso = payload.get("date")

    if not customer or not date_iso:
        return jsonify({"error": "customer and date required"}), 400

    rec = USER_INPUTS_COLL.find_one({"customer": customer, "date": date_iso}, {"_id": 0})
    if not rec:
        return jsonify({"found": False, "record": None})

    rec["gf_hhmm"] = hhmm_from_minutes(rec.get("gf_mins", 0))
    rec["fm_hhmm"] = hhmm_from_minutes(rec.get("fm_mins", 0))
    rec["sm_hhmm"] = hhmm_from_minutes(rec.get("sm_mins", 0))
    rec["um_hhmm"] = hhmm_from_minutes(rec.get("um_mins", 0))
    return jsonify({"found": True, "record": rec})


@app.route("/crm", methods=["GET"])
@login_required(role="crm")
def crm_page():
    customers = list(mongo_connector.get_customer_table_map().keys())
    return render_template("crm_approvals.html", customers=customers, date=date)


@app.route("/api/list-om-pending", methods=["GET"])
@login_required(role="crm")
def api_list_om_pending():
    customer = request.args.get("customer")
    query = {"status": "pending"}
    if customer:
        query["customer"] = customer

    docs = list(
        USER_INPUTS_COLL.find(query, {"_id": 0})
        .sort("date", pymongo.DESCENDING)
        .limit(200)
    )
    return jsonify({"rows": docs})


@app.route("/api/pending-count", methods=["GET"])
@login_required(role="crm")
def api_pending_count():
    total = USER_INPUTS_COLL.count_documents({"status": "pending"})
    return jsonify({"total": int(total)})


@app.route("/api/approve-om-input", methods=["POST"])
@login_required(role="crm")
def api_approve_om_input():
    payload = request.json or {}
    customer = payload.get("customer")
    date_iso = payload.get("date")

    if not customer or not date_iso:
        return jsonify({"error": "customer and date required"}), 400

    res = USER_INPUTS_COLL.update_one(
        {"customer": customer, "date": date_iso},
        {"$set": {
            "status": "approved",
            "approved_by": session.get("user"),
            "approved_at": datetime.now()
        }}
    )
    if res.matched_count == 0:
        return jsonify({"error": "record not found"}), 404

    return jsonify({"ok": True})


@app.route("/api/list-om-approved", methods=["GET"])
@login_required(role="om")
def api_list_om_approved():
    customer = request.args.get("customer")
    q = {"status": "approved"}
    if customer:
        q["customer"] = customer
    docs = list(USER_INPUTS_COLL.find(q, {"_id": 0}).sort("date", pymongo.DESCENDING).limit(500))
    return jsonify({"rows": docs})


@app.route("/api/reject-om-input", methods=["POST"])
@login_required(role="crm")
def api_reject_om_input():
    payload = request.json or {}
    customer = payload.get("customer")
    date_iso = payload.get("date")

    if not customer or not date_iso:
        return jsonify({"error": "customer and date required"}), 400

    res = USER_INPUTS_COLL.update_one(
        {"customer": customer, "date": date_iso},
        {"$set": {
            "status": "rejected",
            "approved_by": session.get("user"),
            "approved_at": datetime.now()
        }}
    )
    if res.matched_count == 0:
        return jsonify({"error": "record not found"}), 404

    return jsonify({"ok": True})


@app.route("/api/get-capacity", methods=["GET"])
@login_required()
def api_get_capacity():
    customer = request.args.get("customer")
    if not customer:
        return jsonify({"error": "customer required"}), 400
    return jsonify({"ac": AC_CAPACITY_MW.get(customer, 0.0), "dc": DC_CAPACITY_MW.get(customer, 0.0)})


# -----------------------
# OM stats (pending / approved counts)
# -----------------------
@app.route("/api/get-om-stats", methods=["GET"])
@login_required()
def api_get_om_stats():
    customer = request.args.get("customer")
    query = {}
    if customer:
        query["customer"] = customer
    pending_count = USER_INPUTS_COLL.count_documents({**query, "status": "pending"})
    approved_count = USER_INPUTS_COLL.count_documents({**query, "status": "approved"})
    rejected_count = USER_INPUTS_COLL.count_documents({**query, "status": "rejected"})
    return jsonify({
        "customer": customer,
        "pending": int(pending_count),
        "approved": int(approved_count),
        "rejected": int(rejected_count)
    })


# -----------------------
# Helper: mimetype for extension
# -----------------------
def _mimetype_for_ext(ext: str) -> str:
    ext = ext.lower()
    if ext == ".xlsm":
        return "application/vnd.ms-excel.sheet.macroEnabled.12"
    return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _insert_logo_if_missing(ws, logo_path: Path, cell="A1", width_px=None, height_px=None):
    try:
        if not logo_path or not Path(logo_path).exists():
            app.logger.debug("Logo not found at %s", logo_path)
            return
        img = XLImage(str(logo_path))
        if width_px:
            img.width = width_px
        if height_px:
            img.height = height_px
        ws.add_image(img, cell)
        app.logger.debug("Inserted logo %s into sheet %s at %s", logo_path, ws.title, cell)
    except Exception:
        app.logger.exception("Failed to insert logo image from %s", logo_path)


# -----------------------
# Helper to generate xlsx file and return send_file response
# -----------------------
def generate_xlsx_file(customer: str, start_iso: str, end_iso: str) -> "flask.wrappers.Response":
    if not customer or not start_iso:
        return ("customer and start_date required", 400)

    try:
        start_dt = datetime.strptime(start_iso, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_iso, "%Y-%m-%d").date()
    except Exception:
        raise ValueError("invalid date format")

    # Determine template path: config.EXCEL_TEMPLATE_PATH preferred, else fallback upload
    tpl_path = Path(EXCEL_TEMPLATE_PATH) if (EXCEL_TEMPLATE_PATH and Path(EXCEL_TEMPLATE_PATH).exists()) else FALLBACK_TEMPLATE_PATH
    tpl_exists = tpl_path.exists()
    tpl_ext = tpl_path.suffix.lower() if tpl_exists else ".xlsx"

    # Load workbook (preserve VBA if xlsm)
    try:
        if tpl_exists:
            if tpl_ext == ".xlsm":
                wb = openpyxl.load_workbook(str(tpl_path), keep_vba=True)
            else:
                wb = openpyxl.load_workbook(str(tpl_path))
            ws = wb.active
            app.logger.debug("Loaded template %s (sheet=%s)", tpl_path, ws.title)
        else:
            app.logger.warning("Template not found (%s). Using blank workbook.", tpl_path)
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "DGR Report"
    except Exception:
        app.logger.exception("Failed to load template; falling back to blank workbook")
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "DGR Report"

    # Re-insert logo if possible (openpyxl cannot restore drawings from template reliably)
    # try:
    #     _insert_logo_if_missing(ws, TEMPLATE_LOGO_PNG, cell="A1", height_px=60)
    # except Exception:
    #     app.logger.exception("Logo insertion attempt failed")

    # Header fields & meta (same as your previous logic)
    ws["C4"] = customer

    LOCATION_MAP = {
        "Imagica": "Tuljapur",
        "TMD": "Turmamidi",
        "PGCIL": "PGCIL",
        "BEL2": "Muradnagar",
        "Caspro": "Tuljapur",
        "Dunung": "Tuljapur",
        "Kasturi": "Tuljapur",
        "Paranjape": "Tuljapur",
        "Mauryaa": "Tuljapur",
        "Vinathi_3": "Tuljapur",
        "Vinathi_4": "Tuljapur",
        "BEL1": "Rajgir",
        "Vinathi_2": "Tuljapur"
    }

    loc_no = {
        "Imagica": "Imagicaa",
        "TMD": "TMD",
        "PGCIL": "PGCIL",
        "BEL2": "BEL 2",
        "Caspro": "Caspro",
        "Dunung": "Dunung",
        "Kasturi": "Kasturi",
        "Paranjape": "Paranjape",
        "Mauryaa": "Mauryaa",
        "Vinathi_3": "Vinati III",
        "Vinathi_4": "Vinati IV",
        "BEL1": "BEL 1",
        "Vinathi_2": "Vinati II"
    }

    site = LOCATION_MAP.get(customer, "LOCATION_PLACEHOLDER")
    ws["C5"] = site
    ws["G4"] = loc_no.get(customer, "LOC_NO_PLACEHOLDER")

    ac = AC_CAPACITY_MW.get(customer, 0.0)
    dc = DC_CAPACITY_MW.get(customer, 0.0)
    ws["K4"] = ac
    ws["K5"] = dc

    ws["C6"] = start_dt.strftime("%Y-%m-%d")
    ws["G6"] = end_dt.strftime("%Y-%m-%d")
    ws["R5"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    start_row = 11
    cur_row = start_row
    rows_meta = []

    end_str_dgr = end_dt.strftime("%d-%b-%Y")
    series_df = get_daily_series(customer, end_str_dgr, n_from_end=30)

    if not series_df.empty:
        mask = (series_df["day"] >= start_dt) & (series_df["day"] <= end_dt)
        sub = series_df.loc[mask].copy()
    else:
        sub = series_df  # empty

    # If no rows, return template (still valid xlsx/xlsm)
    if sub.empty:
        bio = io.BytesIO()
        wb.save(bio)
        bio.seek(0)
        filename = f"{customer}_DGR_{start_iso}_to_{end_iso}{tpl_ext}"
        mimetype = _mimetype_for_ext(tpl_ext)
        return send_file(bio, as_attachment=True, download_name=filename, mimetype=mimetype)

    # Populate rows (same logic as your prior code)
    for _, row in sub.iterrows():
        cur_day = row["day"]
        daily = float(row.get("daily", 0.0))
        mtd = float(row.get("mtd", 0.0))
        ytd = float(row.get("ytd", 0.0))

        daily_plf = compute_plf_for_customer(daily, customer) if (get_base_kw(customer) > 0) else 0.0
        monthly_plf = compute_monthly_plf_for_customer(mtd, customer) if (get_base_kw(customer) > 0) else 0.0
        yearly_plf = compute_yearly_plf_for_customer(ytd, customer) if (get_base_kw(customer) > 0) else 0.0

        rec = USER_INPUTS_COLL.find_one(
            {"customer": customer, "date": cur_day.strftime("%Y-%m-%d"), "status": "approved"},
            {"_id": 0}
        )
        if rec:
            gf_mins = rec.get("gf_mins", 0)
            fm_mins = rec.get("fm_mins", 0)
            sm_mins = rec.get("sm_mins", 0)
            um_mins = rec.get("um_mins", 0)
            weather = rec.get("weather", "")
        else:
            gf_mins = fm_mins = sm_mins = um_mins = 0
            weather = ""

        O_mins = 13 * 60
        P_mins = max(0, O_mins - gf_mins)
        generation_mins = max(0, P_mins - (fm_mins + sm_mins + um_mins))
        plant_avail = round((generation_mins / P_mins) * 100.0, 2) if P_mins > 0 else 0.0

        gf_hhmm = hhmm_from_minutes(gf_mins)
        fm_hhmm = hhmm_from_minutes(fm_mins)
        sm_hhmm = hhmm_from_minutes(sm_mins)
        um_hhmm = hhmm_from_minutes(um_mins)
        O_hhmm = hhmm_from_minutes(O_mins)
        P_hhmm = hhmm_from_minutes(P_mins)

        ws[f"B{cur_row}"] = cur_day.strftime("%d/%m/%Y")
        ws[f"C{cur_row}"] = daily
        ws[f"D{cur_row}"] = daily
        ws[f"E{cur_row}"] = mtd
        ws[f"F{cur_row}"] = ytd
        ws[f"G{cur_row}"] = daily_plf
        ws[f"H{cur_row}"] = monthly_plf
        ws[f"I{cur_row}"] = yearly_plf
        ws[f"J{cur_row}"] = plant_avail
        ws[f"K{cur_row}"] = gf_hhmm
        ws[f"L{cur_row}"] = fm_hhmm
        ws[f"M{cur_row}"] = sm_hhmm
        ws[f"N{cur_row}"] = um_hhmm
        ws[f"O{cur_row}"] = O_hhmm
        ws[f"P{cur_row}"] = P_hhmm

        try:
            q_val = round((P_mins / O_mins) * 100.0, 2) if O_mins > 0 else 0.0
        except Exception:
            q_val = 0.0
        ws[f"Q{cur_row}"] = q_val
        ws[f"R{cur_row}"] = weather

        rows_meta.append({
            "daily": daily,
            "mtd": mtd,
            "ytd": ytd,
            "daily_plf": daily_plf,
            "monthly_plf": monthly_plf,
            "yearly_plf": yearly_plf,
            "plant_avail": plant_avail,
            "gf_mins": gf_mins,
            "fm_mins": fm_mins,
            "sm_mins": sm_mins,
            "um_mins": um_mins,
            "generation_mins": generation_mins,
            "operating_mins": P_mins,
            "grid_availability_pct": q_val
        })

        cur_row += 1

    # Grand totals & styling
    if rows_meta:
        total_daily = sum(r["daily"] for r in rows_meta)
        total_mtd = sum(r["mtd"] for r in rows_meta)
        total_ytd = sum(r["ytd"] for r in rows_meta)
        avg_daily_plf = round(sum(r["daily_plf"] for r in rows_meta) / len(rows_meta), 2)
        avg_monthly_plf = round(sum(r["monthly_plf"] for r in rows_meta) / len(rows_meta), 2)
        avg_yearly_plf = round(sum(r["yearly_plf"] for r in rows_meta) / len(rows_meta), 2)
        avg_plant_avail = round(sum(r["plant_avail"] for r in rows_meta) / len(rows_meta), 2)
        sum_gf = sum(r["gf_mins"] for r in rows_meta)
        sum_fm = sum(r["fm_mins"] for r in rows_meta)
        sum_sm = sum(r["sm_mins"] for r in rows_meta)
        sum_um = sum(r["um_mins"] for r in rows_meta)
        avg_generation_mins = round(sum(r["generation_mins"] for r in rows_meta) / len(rows_meta))
        avg_operating_mins = round(sum(r["operating_mins"] for r in rows_meta) / len(rows_meta))
        avg_grid_avail = round(sum(r["grid_availability_pct"] for r in rows_meta) / len(rows_meta), 2)

        out_row = cur_row + 1
        ws[f"B{out_row}"] = "Grand Total"
        ws[f"C{out_row}"] = total_daily
        ws[f"D{out_row}"] = total_daily
        ws[f"E{out_row}"] = total_mtd
        ws[f"F{out_row}"] = total_ytd
        ws[f"G{out_row}"] = avg_daily_plf
        ws[f"H{out_row}"] = avg_monthly_plf
        ws[f"I{out_row}"] = avg_yearly_plf
        ws[f"J{out_row}"] = avg_plant_avail
        ws[f"K{out_row}"] = hhmm_from_minutes(sum_gf)
        ws[f"L{out_row}"] = hhmm_from_minutes(sum_fm)
        ws[f"M{out_row}"] = hhmm_from_minutes(sum_sm)
        ws[f"N{out_row}"] = hhmm_from_minutes(sum_um)
        ws[f"O{out_row}"] = hhmm_from_minutes(13 * 60)
        ws[f"P{out_row}"] = hhmm_from_minutes(avg_operating_mins)
        ws[f"Q{out_row}"] = avg_grid_avail
        ws[f"R{out_row}"] = ""

    thin = Side(border_style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    first_col = 2
    last_col = 18
    data_start = start_row
    data_end = cur_row - 1

    for r in range(data_start, data_end + 1):
        for c in range(first_col, last_col + 1):
            cell = ws.cell(row=r, column=c)
            cell.border = border
            if isinstance(cell.value, (int, float)):
                cell.alignment = Alignment(horizontal="right", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    if rows_meta:
        gt_row = out_row
        try:
            ws[f"B{gt_row}"].font = Font(bold=True)
        except Exception:
            pass
        for c in range(first_col, last_col + 1):
            cell = ws.cell(row=gt_row, column=c)
            cell.border = border
            cell.font = Font(bold=True)
            cell.alignment = Alignment(horizontal="center", vertical="center")

    # Save to BytesIO and return
    bio = io.BytesIO()
    try:
        wb.save(bio)
    except Exception:
        app.logger.exception("wb.save failed while saving final workbook")
        raise

    # debug copy to disk
    try:
        debug_fn = f"debug_generated{tpl_ext}"
        if os.name == "nt":
            debug_path = Path(r"C:\temp") / debug_fn
        else:
            debug_path = Path("/tmp") / debug_fn
        debug_path.parent.mkdir(parents=True, exist_ok=True)
        with open(debug_path, "wb") as f:
            f.write(bio.getvalue())
        app.logger.debug("Wrote debug workbook to %s", debug_path)
    except Exception:
        app.logger.exception("Failed to write debug workbook to disk")

    bio.seek(0)
    filename = f"{customer}_DGR_{start_iso}_to_{end_iso}{tpl_ext}"
    mimetype = _mimetype_for_ext(tpl_ext)
    return send_file(bio, as_attachment=True, download_name=filename, mimetype=mimetype)


# -----------------------
# Download route (GET & POST)
# -----------------------
@app.route("/download-report", methods=["GET", "POST"])
@login_required()
def download_report():
    """
    GET: /download-report?customer=Imagica&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD
    POST: JSON/form { customer, start_date, end_date }
    """
    if request.method == "GET":
        customer = request.args.get("customer")
        start_iso = request.args.get("start_date")
        end_iso = request.args.get("end_date") or start_iso
    else:
        if request.is_json:
            payload = request.get_json()
            customer = payload.get("customer")
            start_iso = payload.get("start_date")
            end_iso = payload.get("end_date") or start_iso
        else:
            customer = request.form.get("customer")
            start_iso = request.form.get("start_date")
            end_iso = request.form.get("end_date") or start_iso

    if not customer or not start_iso:
        return "customer and start_date are required", 400

    app.logger.debug("download-report called: method=%s user=%s customer=%s start=%s end=%s",
                     request.method, session.get("user"), customer, start_iso, end_iso)
    return generate_xlsx_file(customer, start_iso, end_iso)


# -----------------------
# Preview report (unchanged)
# -----------------------
@app.route("/preview-report", methods=["GET"])
@login_required()
def preview_report():
    customer = request.args.get("customer")
    if not customer:
        return "customer required", 400

    single_date = request.args.get("date")
    start_iso = request.args.get("start_date") or single_date
    end_iso = request.args.get("end_date") or single_date or start_iso

    if not start_iso:
        return "start_date or date required", 400

    try:
        start_dt = datetime.strptime(start_iso, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end_iso, "%Y-%m-%d").date()
    except Exception:
        return "invalid date format (expected YYYY-MM-DD)", 400

    end_str_dgr = end_dt.strftime("%d-%b-%Y")
    series_df = get_daily_series(customer, end_str_dgr, n_from_end=30)

    if not series_df.empty:
        mask = (series_df["day"] >= start_dt) & (series_df["day"] <= end_dt)
        sub = series_df.loc[mask].copy()
    else:
        sub = series_df

    ac = AC_CAPACITY_MW.get(customer, 0.0)
    dc = DC_CAPACITY_MW.get(customer, 0.0)

    rows = []
    if not sub.empty:
        for _, row in sub.iterrows():
            daily = float(row.get("daily", 0.0))
            mtd = float(row.get("mtd", 0.0))
            ytd = float(row.get("ytd", 0.0))
            rows.append({
                "date": row["day"].strftime("%Y-%m-%d"),
                "daily": round(daily, 2),
                "mtd": round(mtd, 2),
                "ytd": round(ytd, 2),
                "plf": compute_plf_for_customer(daily, customer) if (get_base_kw(customer) > 0) else None
            })

    return render_template("preview.html", customer=customer, start=start_iso, end=end_iso, ac=ac, dc=dc, rows=rows)


@app.route("/_list_routes", methods=["GET"])
def _list_routes():
    lines = []
    for rule in app.url_map.iter_rules():
        lines.append(f"{rule}  ->  {sorted(rule.methods)}")
    return "<pre>" + "\n".join(sorted(lines)) + "</pre>"


# -----------------------
# Run
# -----------------------
if __name__ == "__main__":
    app.run(debug=True, use_reloader=False, host="0.0.0.0", port=5000)
