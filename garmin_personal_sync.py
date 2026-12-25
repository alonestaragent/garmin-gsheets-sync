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
# =====================================
# MARATHON TRAINING: RUNNING ACTIVITIES
# =====================================

from datetime import timedelta


# Retrieve runs from the previous 30 days.
# This also helps recover activities missed
# by an earlier synchronization.

running_start = (
    TODAY - timedelta(days=30)
).isoformat()

running_end = TODAY.isoformat()


# =====================================
# RETRIEVE RUNNING ACTIVITIES
# =====================================

running_activities = []

page_size = 100
offset = 0

while True:
    batch = get_data(
        "/activitylist-service/activities/search/activities",
        params={
            "startDate": running_start,
            "endDate": running_end,
            "start": offset,
            "limit": page_size,
        },
    )

    if not isinstance(batch, list):
        raise RuntimeError(
            "Unexpected Garmin activity response"
        )

    running_activities.extend(batch)

    if len(batch) < page_size:
        break

    offset += len(batch)


# =====================================
# CONNECT TO RUNNING WORKSHEET
# =====================================

running_sheet_name = "Running & Walking Activities"

try:
    running_sheet = spreadsheet.worksheet(
        running_sheet_name
    )

except gspread.WorksheetNotFound:

    running_sheet = spreadsheet.add_worksheet(
        title=running_sheet_name,
        rows=3000,
        cols=11,
    )


running_headers = [
    "Activity ID",
    "Date",
    "Activity Name",
    "Distance (km)",
    "Duration (min)",
    "Pace (min/km)",
    "Average HR",
    "Maximum HR",
    "Elevation Gain (m)",
    "Calories",
    "Activity Type",
]

if running_sheet.row_values(1) != running_headers:

    running_sheet.update(
        range_name="A1:K1",
        values=[running_headers],
    )


# =====================================
# PREVENT DUPLICATE ACTIVITIES
# =====================================

existing_ids = {
    str(activity_id): row_number
    for row_number, activity_id in enumerate(
        running_sheet.col_values(1),
        start=1,
    )
    if row_number > 1 and activity_id
}


# =====================================
# PROCESS RUNNING ACTIVITIES
# =====================================

def number_or_blank(value):
    if value is None or value == "":
        return ""
    try:
        return float(value)
    except (TypeError, ValueError):
        return ""


new_runs = 0
updated_runs = 0

for activity in running_activities:
    activity_type_data = activity.get("activityType") or {}

    activity_type = activity_type_data.get(
        "typeKey", ""
    ).lower()

    allowed_types = {
        "running",
        "trail_running",
        "treadmill_running",
        "walking",
        "speed_walking",
        "hiking",
    }

    if activity_type not in allowed_types:
        continue
        
    activity_id = activity.get("activityId")

    if activity_id is None:
        continue

    activity_id = str(activity_id)

    activity_name = activity.get(
        "activityName", ""
    )

    start_time = activity.get(
        "startTimeLocal", ""
    )

    activity_date = start_time[:10]

    distance_m = number_or_blank(
        activity.get("distance")
    )

    duration_s = number_or_blank(
        activity.get("duration")
    )

    if distance_m == "":
        distance_km = ""
    else:
        distance_km = round(
            distance_m / 1000, 2
        )

    if duration_s == "":
        duration_min = ""
    else:
        duration_min = round(
            duration_s / 60, 2
        )

    # Calculate pace as minutes per kilometre.

    if (
        distance_m != ""
        and duration_s != ""
        and distance_m > 0
    ):
        pace_minutes = (
            duration_s / 60
        ) / (distance_m / 1000)

        pace_total_seconds = round(
            pace_minutes * 60
        )

        pace = (
            f"{pace_total_seconds // 60}:"
            f"{pace_total_seconds % 60:02d}"
        )
    else:
        pace = ""

    avg_hr = activity.get(
        "averageHR", ""
    )

    max_hr = activity.get(
        "maxHR", ""
    )

    elevation = activity.get(
        "elevationGain", ""
    )

    calories = activity.get(
        "calories", ""
    )

    row = [
        activity_id,
        activity_date,
        activity_name,
        distance_km,
        duration_min,
        pace,
        avg_hr,
        max_hr,
        elevation,
        calories,
        activity_type,
    ]

    if activity_id in existing_ids:

        row_number = existing_ids[activity_id]

        running_sheet.update(
            range_name=f"A{row_number}:K{row_number}",
            values=[row],
        )

        updated_runs += 1

    else:

        running_sheet.append_row(row)

        new_row_number = len(
            running_sheet.col_values(1)
        )

        existing_ids[activity_id] = new_row_number

        new_runs += 1


print(
    f"Running synchronization complete. "
    f"New: {new_runs}, "
    f"Updated: {updated_runs}"
)

print(f"Garmin health metrics synchronized for {DATE}")
