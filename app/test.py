import os
import json
import time
import requests
from datetime import datetime

# =====================================================
# BANXX UAT CONFIGURATION
# =====================================================

BASE_URL = os.getenv(
    "BANXX_API_BASE_URL",
    "https://loannet.in:8000"
).rstrip("/")

API_KEY = "f7b53b75-e615-41ee-8301-4f912c817f9f"

TIMEOUT = int(os.getenv("BANXX_TIMEOUT_SECONDS", "35"))
WAIT_FOR_ALL_OFFERS = int(
    os.getenv("BANXX_WAIT_FOR_ALL_OFFERS", "0")
)

if not API_KEY:
    raise RuntimeError("BANXX_API_KEY is missing")

HEADERS = {
    "apikey": API_KEY,
    "Content-Type": "application/json",
    "Accept": "application/json",
}


# =====================================================
# TEST CUSTOMER DATA
# Replace these with valid UAT test customer details
# =====================================================

employment_status = 1  # 1 = Salaried, 2 = Self-employed

lead_payload = {
    "mobileNumber": "9999999999",
    "firstName": "Test",
    "lastName": "Customer",
    "pan": "ABCDE1234F",
    "dob": "1995-01-15",
    "email": "test@example.com",
    "pincode": "110001",
    "monthlyIncome": 50000,

    "consumerConsentDate": datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    ),
    "consumerConsentIp": "127.0.0.1",

    "employmentStatus": employment_status,

    "waitForAllOffers": WAIT_FOR_ALL_OFFERS,
}


# =====================================================
# EMPLOYMENT-SPECIFIC REQUIRED FIELDS
# =====================================================

if employment_status == 1:
    # Salaried
    lead_payload.update({
        "employerName": "Test Company",
        "officePincode": "110001",
    })

elif employment_status == 2:
    # Self-employed
    lead_payload.update({
        "businessRegistrationType": 1,
        "residenceType": 1,
        "businessEntityType": 1,
        "businessCurrentTurnover": 2,
        "businessYears": 2,
        "businessAccount": 1,
    })


# =====================================================
# HELPER
# =====================================================

def print_response(response):
    print("HTTP Status:", response.status_code)

    try:
        data = response.json()
        print(json.dumps(data, indent=2))
        return data
    except ValueError:
        print(response.text)
        return None


def api_request(method, url, payload=None):
    try:
        response = requests.request(
            method=method,
            url=url,
            headers=HEADERS,
            json=payload,
            timeout=TIMEOUT,
        )

        data = print_response(response)

        if not response.ok:
            print("\nAPI request failed. Stopping test.")
            return None

        if isinstance(data, dict):
            if str(data.get("success", "")).lower() == "false":
                print("\nBanxx returned success=false. Stopping test.")
                return None

        return data

    except requests.RequestException as error:
        print("Request error:", error)
        return None


# =====================================================
# STEP 1: CREATE LEAD
# =====================================================

print("\n" + "=" * 60)
print("STEP 1: BANXX CREATE PERSONAL LOAN LEAD")
print("=" * 60)

create_lead_url = (
    f"{BASE_URL}/api/v2/partner/create-lead"
)

print("URL:", create_lead_url)

lead_response = api_request(
    "POST",
    create_lead_url,
    lead_payload,
)

if not lead_response:
    raise SystemExit(1)

lead_id = lead_response.get("leadId")

if not lead_id:
    print("No leadId found in Banxx response.")
    raise SystemExit(1)

print("\nLead created successfully.")
print("Lead ID:", lead_id)


# =====================================================
# STEP 2: GET OFFERS
# =====================================================

print("\n" + "=" * 60)
print("STEP 2: BANXX GET PERSONAL LOAN OFFERS")
print("=" * 60)

# Docs: Personal Loans Get Offers / Get Statuses API
offers_url = (
    f"{BASE_URL}/api/partner/get-offers/{lead_id}"
)

# Docs recommend waiting about 15 seconds when
# waitForAllOffers is 2. With 0, Banxx waits up to
# 15 seconds during lead creation.
if WAIT_FOR_ALL_OFFERS == 2:
    print("Waiting 15 seconds for offers...")
    time.sleep(15)

print("URL:", offers_url)

offers_response = api_request(
    "GET",
    offers_url,
)

if offers_response is None:
    print("Could not retrieve offers.")


# =====================================================
# STEP 3: GET SUMMARY
# =====================================================

print("\n" + "=" * 60)
print("STEP 3: BANXX GET SUMMARY")
print("=" * 60)

summary_url = (
    f"{BASE_URL}/api/partner/get-summary/{lead_id}"
)

print("URL:", summary_url)

summary_response = api_request(
    "GET",
    summary_url,
)

if summary_response is None:
    print("Could not retrieve summary.")


# =====================================================
# COMPLETE
# =====================================================

print("\n" + "=" * 60)
print("BANXX API TEST FINISHED")
print("=" * 60)

