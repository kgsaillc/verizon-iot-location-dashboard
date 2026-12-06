# Verizon ThingSpace IoT Location Dashboard

User-friendly Streamlit interface for the official Verizon Python SDK (`sdksio-verizon-apis-sdk`).

## Features
- Live / current device location (synchronous API)
- Asynchronous location reports (for bulk or snapshot history)
- **Hyper Precise Location (Bullseye / RTK)** — status check, enable/disable, callback registration, aggregated & session usage reports
- Interactive map (Folium)
- Credential management (OAuth + optional VZ-M2M token)
- Notes on Apple Business Manager integration (includes Organization ID 1471185171984517632)

## Setup

```bash
pip install -r requirements.txt
```

## Run

```bash
streamlit run verizon_iot_location_dashboard.py
```

## Credentials
Set via environment variables (recommended) or the sidebar:

- `VERIZON_CLIENT_ID`
- `VERIZON_CLIENT_SECRET`
- `VERIZON_VZ_TOKEN` (optional)
- `VERIZON_ACCOUNT` (e.g. 1234567890-00001)
- `APPLE_ORG_ID` (optional, defaults to 1471185171984517632)

**Security**: Never hardcode secrets. Prefer environment variables or Streamlit secrets.

## Usage Notes
- Account name format: `##########-#####`
- Device lines: `id,kind,mdn` (kind = imei, meid, etc.; mdn = 10-digit)
- Location consent must be granted for devices in ThingSpace.
- Synchronous location: max 20 devices. Use reports for more.
- Hyper Precise Location requires RTK-capable devices and account subscription.

## Apple Business Manager
The Verizon SDK focuses on IoT connectivity and device management protocols (OMA-DM / LWM2M). ABM is handled separately via Apple’s portal and your chosen MDM. Verizon’s Mobile Device Enrollment program can help enroll purchased Apple devices into ABM.

## Official Resources
- https://thingspace.verizon.com/documentation.html
- https://github.com/sdks-io/verizon-apis-python-sdk
