# config.py
"""
Central configuration for DGR app:
- CUSTOMER_TABLES: friendly name -> mongo collection
- TMD_INVERTER_COLS: explicit inverter column names for TMD
- PLF_BASE: capacity baseline used to compute PLF (in kW or MW - choose one convention; below uses kW)
- AC_CAPACITY_MW / DC_CAPACITY_MW: used for Excel header and PLF computations (MW)
"""

# map friendly customer name -> Mongo collection name
CUSTOMER_TABLES = {
    "Imagica": "opcua_data",
    "BEL2": "BEL2",
    "Caspro": "Caspro",
    "Dunung": "Dunung",
    "Kasturi": "Kasturi",
    "Mauryaa": "Mauryaa",
    "Paranjape": "Paranjape",
    "BEL1": "Rajgir",
    "Vinathi_2": "PSS",
    "Vinathi_3": "Vinathi_3",
    "Vinathi_4": "Vinathi_4",
    "TMD": "TMD",
    "PGCIL": "PGCIL"
}

# TMD inverter columns (explicit list)
TMD_INVERTER_COLS = [
    "T1_CIS01_INV1_1_GenPowerToday",
    "T1_CIS01_INV1_2_GenPowerToday",
    "T1_CIS01_INV1_3_GenPowerToday",
    "T1_CIS01_INV1_4_GenPowerToday",
    "T1_CIS02_INV1_1_GenPowerToday",
    "T1_CIS02_INV1_2_GenPowerToday",
    "T1_CIS02_INV1_3_GenPowerToday",
    "T2_INV1_GenPowerToday",
    "T2_INV2_GenPowerToday"
]

# PLF base - I recommend storing base capacity in kW for direct use in formula:
# PLF% = (daily_kWh) / (base_kW * 24) * 100
PLF_BASE_KW = {
    "Imagica": 3.06,
    "PGCIL": 26.56,
    "TMD": 10,
    "BEL2": 20,
    "Caspro": 3.05,
    "Dunung": 3.08,
    "Kasturi": 3.00,
    "Paranjape": 2.11,
    "Mauryaa": 3.08,
    "Vinathi_3": 3.00,
    "Vinathi_4": 3.07,
    "BEL1": 10.00,
    "Vinathi_2": 25.00
}

# Keep AC/DC in MW as you provided (used for Excel header)
AC_CAPACITY_MW = {
    "Imagica": 5.5,
    "PGCIL": 85,
    "TMD": 9,
    "BEL2": 2,
    "Caspro": 3.35,
    "Dunung": 4,
    "Kasturi": 6.9,
    "Paranjape": 4,
    "Mauryaa": 4,
    "Vinathi_3": 7.5,
    "Vinathi_4": 4.6,
    "BEL1": 1,
    "Vinathi_2": 5
}

DC_CAPACITY_MW = {
    "Imagica": 8,
    "PGCIL": 107.95,
    "TMD": 11.66,
    "BEL2": 2.2,
    "Caspro": 4.98,
    "Dunung": 6,
    "Kasturi": 10,
    "Paranjape": 6,
    "Mauryaa": 6,
    "Vinathi_3": 11.25,
    "Vinathi_4": 6.9,
    "BEL1": 1.1,
    "Vinathi_2": 7.5
}

# Excel template path
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent

EXCEL_TEMPLATE_PATH = Path(
    os.environ.get(
        "EXCEL_TEMPLATE_PATH",
        "/app/excel_templates/Energy report template.xlsx"   # <-- FIXED PATH
    )
)

