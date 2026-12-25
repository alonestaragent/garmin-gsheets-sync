import os
import json
import statistics

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
import gspread


# ============================================
# CONFIGURATION
# ============================================

BASE_URL = "https://personal.connectapi.garmin.com"

GARMIN_API_KEY = os.environ["GARMIN_API_KEY"].strip()

GOOGLE_CREDENTIALS = json.loads(
    os.environ["GOOGLE_CREDENTIALS"]
)

SHEET_ID = os.environ["SHEET_ID"]

TODAY = datetime.now(
    ZoneInfo("Europe/Warsaw")
).date()

REPORT_DATE = TODAY - timedelta(days=1)

DATE = REPORT_DATE.isoformat()

ACTIVITY_LOOKBACK_DAYS = 30


# ============================================
# AUTHENTICATION
# ============================================

if not GARMIN_API_KEY:
    raise RuntimeError("GARMIN_API_KEY is empty")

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

if not access_token:
    raise RuntimeError("Garmin returned an empty token")

headers = {
    "Authorization": f"Bearer {access_token}",
    "Accept": "*/*",
}


# ============================================
# HELPER FUNCTIONS
# ============================================

def get_data(endpoint, params=None):

    response = requests.get(
        BASE_URL + endpoint,
        headers=headers,
        params=params,
        timeout=30,
    )

    response.raise_for_status()

    if not response.content:
        return None

    return response.json()


def optional_data(endpoint, params=None):

    try:
        return get_data(endpoint, params)

    except requests.RequestException as error:
        print(
            f"Optional Garmin endpoint unavailable: "
            f"{endpoint}: {type(error).__name__}"
        )
        return None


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


def safe_float(number):

    try:
        if number is None or number == "":
            return None

        return float(number)

    except (ValueError, TypeError):
        return None


def sheet_number(number):

    return "" if number is None else number


def get_worksheet(spreadsheet, name, columns):

    try:
        return spreadsheet.worksheet(name)

    except gspread.WorksheetNotFound:
        return spreadsheet.add_worksheet(
            title=name,
            rows=3000,
            cols=columns,
        )


def upsert_by_id(worksheet, identifier, row):

    existing = worksheet.col_values(1)

    identifier = str(identifier)

    if identifier in existing:

        row_number = existing.index(identifier) + 1

        last_column = chr(64 + len(row))

        worksheet.update(
            range_name=(
                f"A{row_number}:"
                f"{last_column}{row_number}"
            ),
            values=[row],
        )

    else:
        worksheet.append_row(row)


# ============================================
# CONNECT GOOGLE SHEETS
# ============================================

google_client = gspread.service_account_from_dict(
    GOOGLE_CREDENTIALS
)

spreadsheet = google_client.open_by_key(
    SHEET_ID
)


# ============================================
# DAILY GARMIN SUMMARY
# ============================================

daily_data = get_data(
    "/usersummary-service/v2/dailysummaries",
    params={
        "startDate": DATE,
        "endDate": DATE,
    },
)

daily = first_record(daily_data)


# ============================================
# SAVE RAW DATA
# ============================================

raw_sheet = get_worksheet(
    spreadsheet,
    "Garmin Raw Data",
    2,
)

raw_sheet.update(
    range_name="A1:B1",
    values=[["Date", "Garmin Data"]],
)

upsert_by_id(
    raw_sheet,
    DATE,
    [
        DATE,
        json.dumps(
            daily_data,
            ensure_ascii=False
