from dgr_connector import get_irradiation_value_by_range

v = get_irradiation_value_by_range(
    "Imagica",
    "27-Nov-2025",
    range_type="daily",
    n_from_end=10
)
print("Irradiation:", v.__round__(2))
