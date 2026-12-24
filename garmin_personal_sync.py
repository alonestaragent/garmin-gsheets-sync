import os
import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import gspread


# =====================================
# CONFIGURATION
# =====================================

GARMIN_API_KEY = os.environ["GARMIN_API_KEY"].strip()

GOOGLE_CREDENTIALS = json.loads(
    os.environ["GOOGLE_CREDENTIALS"]
)

SHEET_ID = os.environ["SHEET_ID"]

BASE_URL = "https://personal.connectapi.garmin.com"

# Use Poland's local calendar date
TODAY = datetime.now(
    ZoneInfo("Europe/Warsaw")
).date()

# The previous completed day is more
# suitable for daily health reporting.
REPORT_DATE = TODAY - timedelta(days=1)

DATE = REPORT_DATE.isoformat()


# =====================================
# GARMIN AUTHENTICATION
# =====================================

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

token_response.raise_for_status()

access_token = token_response.text.strip()

headers = {
    "Authorization": f"Bearer {access_token}",
    "Accept": "*/*",
}


# =====================================
# HELPER FUNCTIONS
# =====================================

def get_data(endpoint, params=None):

    response = requests.get(
        BASE_URL + endpoint,
        headers=headers,
        params=params,
        timeout=30,
    )

    response.raise_for_status()

    if response.status_code == 204:
        return None

    if not response.content:
        return None

    return response.json()


def first_record(data):

    if isinstance(data, list):
        return data[0] if data else {}

    if isinstance(data, dict):
        return data

    return {}


def value(data, *keys):

    if not isinstance(data, dict):
        return ""

    for key in keys:
        result = data.get(key)

        if result is not None:
            return result

    return ""


# =====================================
# RETRIEVE DAILY SUMMARY
# =====================================

daily_data = get_data(
    "/usersummary-service/v2/dailysummaries",
    params={
        "startDate": DATE,
        "endDate": DATE,
    },
)

daily = first_record(daily_data)


# =====================================
# RETRIEVE HRV
# =====================================

hrv_data = get_data(
    f"/hrv-service/hrv/{DATE}"
)

hrv = first_record(hrv_data)

hrv_summary = hrv.get("hrvSummary") or {}


# =====================================
# RETRIEVE SLEEP
# =====================================

sleep_data = get_data(
    "/sleep-service/sleep/dailySleep",
    params={
        "date": DATE,
    },
)

sleep = first_record(sleep_data)

sleep_details = sleep.get("dailySleepDTO") or sleep

sleep_seconds = value(
    sleep_details,
    "sleepTimeSeconds",
    "totalSleepSeconds",
)

if isinstance(sleep_seconds, (int, float)):
    sleep_hours = round(sleep_seconds / 3600, 2)
else:
    sleep_hours = ""


# =====================================
# EXTRACT METRICS
# =====================================

resting_hr = value(
    daily,
    "restingHeartRate",
)

hrv_night = value(
    hrv_summary,
    "lastNightAvg",
)

hrv_weekly = value(
    hrv_summary,
    "weeklyAvg",
)

body_battery_high = value(
    daily,
    "bodyBatteryHighestValue",
)

body_battery_low = value(
    daily,
    "bodyBatteryLowestValue",
)

stress = value(
    daily,
    "averageStressLevel",
)

steps = value(
    daily,
    "totalSteps",
)


# Sleep Score may have a nested structure.
sleep_scores = sleep_details.get("sleepScores") or {}

overall_score = sleep_scores.get("overall") or {}

if isinstance(overall_score, dict):
    sleep_score = overall_score.get("value", "")
else:
    sleep_score = overall_score


# =====================================
# CONNECT TO GOOGLE SHEETS
# =====================================

google_client = gspread.service_account_from_dict(
    GOOGLE_CREDENTIALS
)

spreadsheet = google_client.open_by_key(
    SHEET_ID
)


# =====================================
# CREATE HEALTH METRICS WORKSHEET
# =====================================

sheet_name = "Health Metrics"

try:
    worksheet = spreadsheet.worksheet(sheet_name)

except gspread.WorksheetNotFound:

    worksheet = spreadsheet.add_worksheet(
        title=sheet_name,
        rows=2000,
        cols=10,
    )


column_headers = [
    "Date",
    "Resting HR",
    "HRV",
    "HRV 7-Day Avg",
    "Sleep Hours",
    "Sleep Score",
    "Body Battery High",
    "Body Battery Low",
    "Stress",
    "Steps",
]

if worksheet.row_values(1) != column_headers:
    worksheet.update(
        range_name="A1:J1",
        values=[column_headers],
    )


# =====================================
# PREPARE DAILY ROW
# =====================================

row = [
    DATE,
    resting_hr,
    hrv_night,
    hrv_weekly,
    sleep_hours,
    sleep_score,
    body_battery_high,
    body_battery_low,
    stress,
    steps,
]


# =====================================
# INSERT OR UPDATE DATA
# =====================================

existing_dates = worksheet.col_values(1)

if DATE in existing_dates:

    row_number = existing_dates.index(DATE) + 1

    worksheet.update(
        range_name=f"A{row_number}:J{row_number}",
        values=[row],
    )

else:

    worksheet.append_row(row)


print(f"Garmin health metrics synchronized for {DATE}")
