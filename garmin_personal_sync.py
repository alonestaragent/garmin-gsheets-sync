import os
import json
from datetime import date

import requests
import gspread


# 1. Read credentials from GitHub Secrets

GARMIN_API_KEY = os.environ["GARMIN_API_KEY"].strip()
GOOGLE_CREDENTIALS = json.loads(
    os.environ["GOOGLE_CREDENTIALS"]
)
SHEET_ID = os.environ["SHEET_ID"]


# 2. Authenticate with Garmin

BASE_URL = "https://personal.connectapi.garmin.com"

token_response = requests.post(
    BASE_URL
    + "/personalapitoken-service/personal-api/"
    + "personal-api-key/token",
    headers={
        "Authorization": f"ApiKey {GARMIN_API_KEY}",
        "Accept": "*/*",
    },
    timeout=30,
)
if not GARMIN_API_KEY:
    raise RuntimeError("GARMIN_API_KEY is empty")

if not token_response.ok:
    raise RuntimeError(
        f"Garmin authentication failed: HTTP {token_response.status_code}"
    )
token_response.raise_for_status()

# Garmin returns the bearer token as text.
access_token = token_response.text.strip()


# 3. Retrieve Garmin health data

today = date.today().isoformat()

response = requests.get(
    BASE_URL + "/usersummary-service/v2/dailysummaries",
    headers={
        "Authorization": f"Bearer {access_token}",
        "Accept": "*/*",
    },
    params={
        "startDate": today,
        "endDate": today,
    },
    timeout=30,
)

response.raise_for_status()

data = response.json() if response.content else None


# 4. Connect to Google Sheets

google_client = gspread.service_account_from_dict(
    GOOGLE_CREDENTIALS
)

spreadsheet = google_client.open_by_key(SHEET_ID)

try:
    worksheet = spreadsheet.worksheet("Garmin Raw Data")
except gspread.WorksheetNotFound:
    worksheet = spreadsheet.add_worksheet(
        title="Garmin Raw Data",
        rows=1000,
        cols=2,
    )
    worksheet.append_row(["Date", "Garmin Data"])


# 5. Update today's data

dates = worksheet.col_values(1)

row_data = [
    today,
    json.dumps(data, ensure_ascii=False),
]

if today in dates:
    row_number = dates.index(today) + 1
    worksheet.update(
        range_name=f"A{row_number}:B{row_number}",
        values=[row_data],
    )
else:
    worksheet.append_row(row_data)


print("Garmin synchronization completed successfully.")

# ============================================
# MARATHON TRAINING RECOVERY MONITOR
# ============================================

from statistics import median


def safe_float(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (ValueError, TypeError):
        return None


# ============================================
# LOAD HISTORICAL HEALTH METRICS
# ============================================

health_sheet = spreadsheet.worksheet(
    "Health Metrics"
)

records = health_sheet.get_all_records()

# Use up to 14 previous days as a baseline.
# Exclude the day currently being assessed.

previous_records = sorted(
    [
        record for record in records
        if str(record.get("Date", "")) < DATE
    ],
    key=lambda record: str(record.get("Date", "")),
    reverse=True,
)[:14]


def historical_median(column):

    values = [
        safe_float(record.get(column))
        for record in previous_records
    ]

    values = [
        number for number in values
        if number is not None and number > 0
    ]

    if len(values) < 7:
        return None

    return median(values)


baseline_hrv = historical_median("HRV")

baseline_resting_hr = historical_median(
    "Resting HR"
)


# ============================================
# ANALYZE RECOVERY INDICATORS
# ============================================

warnings = []

current_hrv = safe_float(hrv_night)

current_resting_hr = safe_float(resting_hr)

current_sleep = safe_float(sleep_hours)


# HRV warning:
# More than 20% below personal baseline.

if (
    baseline_hrv is not None
    and current_hrv is not None
    and current_hrv < baseline_hrv * 0.80
):
    warnings.append(
        "HRV significantly below recent baseline"
    )


# Resting heart rate warning:
# More than 7 bpm above personal baseline.

if (
    baseline_resting_hr is not None
    and current_resting_hr is not None
    and current_resting_hr > baseline_resting_hr + 7
):
    warnings.append(
        "Resting heart rate elevated"
    )


# Sleep warning:
# Less than 6 hours.

if (
    current_sleep is not None
    and current_sleep < 6
):
    warnings.append(
        "Short sleep duration"
    )


# ============================================
# CLASSIFY RECOVERY STATUS
# ============================================

available_indicators = sum([
    baseline_hrv is not None
        and current_hrv is not None,
    baseline_resting_hr is not None
        and current_resting_hr is not None,
    current_sleep is not None,
])

if available_indicators < 2:

    recovery_status = "INSUFFICIENT DATA"

elif len(warnings) >= 2:

    recovery_status = "RED"

elif len(warnings) == 1:

    recovery_status = "YELLOW"

else:

    recovery_status = "GREEN"


# ============================================
# WRITE RESULTS TO GOOGLE SHEETS
# ============================================

try:
    recovery_sheet = spreadsheet.worksheet(
        "Recovery Monitor"
    )

except gspread.WorksheetNotFound:

    recovery_sheet = spreadsheet.add_worksheet(
        title="Recovery Monitor",
        rows=2000,
        cols=4,
    )


headers = [
    "Date",
    "Recovery Status",
    "Warning Count",
    "Warnings",
]

recovery_sheet.update(
    range_name="A1:D1",
    values=[headers],
)

recovery_row = [
    DATE,
    recovery_status,
    len(warnings),
    "; ".join(warnings),
]

existing_dates = recovery_sheet.col_values(1)

if DATE in existing_dates:

    row_number = existing_dates.index(DATE) + 1

    recovery_sheet.update(
        range_name=f"A{row_number}:D{row_number}",
        values=[recovery_row],
    )

else:

    recovery_sheet.append_row(recovery_row)


# ============================================
# DISPLAY RESULT
# ============================================

print(
    f"Recovery assessment completed: "
    f"{recovery_status}"
)
