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
