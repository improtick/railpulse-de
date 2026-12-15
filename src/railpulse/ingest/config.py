"""What we ingest. Kept in code (reviewed in PRs), not in app settings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Hub:
    """A station we poll, with coordinates from the DB station CSV (for weather matching)."""

    name: str
    lat: float
    lon: float


# 20 long-distance hubs: they carry most ICE/IC traffic, so most delay minutes.
HUBS: dict[str, Hub] = {
    "8000105": Hub("Frankfurt(Main)Hbf", 50.107145, 8.663789),
    "8000261": Hub("München Hbf", 48.140232, 11.558335),
    "8002549": Hub("Hamburg Hbf", 53.552736, 10.006909),
    "8000207": Hub("Köln Hbf", 50.94303, 6.958729),
    "8011160": Hub("Berlin Hbf", 52.525592, 13.369545),
    "8000096": Hub("Stuttgart Hbf", 48.784084, 9.181635),
    "8000085": Hub("Düsseldorf Hbf", 51.219962, 6.794319),
    "8000152": Hub("Hannover Hbf", 52.376761, 9.741021),
    "8010205": Hub("Leipzig Hbf", 51.3454712, 12.3820639),
    "8000284": Hub("Nürnberg Hbf", 49.445616, 11.082989),
    "8000080": Hub("Dortmund Hbf", 51.517896, 7.45929),
    "8000098": Hub("Essen Hbf", 51.451355, 7.014793),
    "8000244": Hub("Mannheim Hbf", 49.479354, 8.468921),
    "8010085": Hub("Dresden Hbf", 51.040563, 13.732035),
    "8000050": Hub("Bremen Hbf", 53.083481, 8.813834),
    "8000191": Hub("Karlsruhe Hbf", 48.993515, 8.402181),
    "8070003": Hub("Frankfurt(M) Flughafen Fernbf", 50.053167, 8.570185),
    "8003200": Hub("Kassel-Wilhelmshöhe", 51.313114, 9.446898),
    "8000115": Hub("Fulda", 50.554723, 9.683977),
    "8000260": Hub("Würzburg Hbf", 49.801796, 9.93578),
}

# Poll every 2 minutes; each poll covers 20 min back (to catch REAL times) and
# 10 min ahead. 30 minutes stays under OpenBoards' 50-entries-per-type cap (profiling).
POLL_EVERY_MIN = 2
WINDOW_BACK_MIN = 20
WINDOW_AHEAD_MIN = 10

STATIONS_CSV_URL = (
    "https://raw.githubusercontent.com/grensen/JL_DB_Train_Stations/master/D_Bahnhof_2020_alle.CSV"
)
HISTORY_URL = (
    "https://huggingface.co/datasets/piebro/deutsche-bahn-data/resolve/main/"
    "monthly_processed_data/data-{month}.parquet"
)
HISTORY_MONTHS_BACK = 3  # land the last 3 complete months once
