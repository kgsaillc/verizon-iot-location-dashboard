import streamlit as st
import pandas as pd
import folium
from streamlit_folium import st_folium
from datetime import datetime, timedelta
import time
import os

# Verizon SDK imports
try:
    from verizon.verizon_client import VerizonClient
    from verizon.http.auth.thingspace_oauth import ThingspaceOauthCredentials
    from verizon.http.auth.vz_m2m_token import VZM2mTokenCredentials
    from verizon.models.location_request import LocationRequest
    from verizon.models.device_info import DeviceInfo
    from verizon.models.accuracy_mode_enum import AccuracyModeEnum
    from verizon.models.cache_mode_enum import CacheModeEnum
    from verizon.configuration import Environment
    # Hyper Precise Location models
    from verizon.models.bullseye_service_request import BullseyeServiceRequest
    from verizon.models.device_service_request import DeviceServiceRequest
    from verizon.models.hpl_bullseye_enable import HplBullseyeEnable
    from verizon.models.hyper_precise_location_callback import HyperPreciseLocationCallback
    from verizon.models.aggregate_session_report_request import AggregateSessionReportRequest
    from verizon.models.session_report_request import SessionReportRequest
    SDK_AVAILABLE = True
except ImportError:
    SDK_AVAILABLE = False

st.set_page_config(page_title="Verizon IoT / MDM Location Dashboard", layout="wide", page_icon="📍")

st.title("📍 Verizon ThingSpace IoT Device Location Dashboard")
st.markdown("""
**User-friendly interface** using the official **sdksio-verizon-apis-sdk** (Python 3) for Verizon ThingSpace IoT APIs.

### Features
- Live (current) location of enrolled IoT devices
- Location reports / history (asynchronous reports for bulk or historical-style retrieval)
- **Hyper Precise Location (Bullseye / RTK)** — status, enable/disable, callbacks, session & usage reports
- Map visualization
- Notes on Apple Business Manager integration

> **Security Warning**: Prefer environment variables or Streamlit secrets. Never commit secrets to code.
""")

if not SDK_AVAILABLE:
    st.error("Verizon SDK not installed. Run: `pip install sdksio-verizon-apis-sdk streamlit pandas folium streamlit-folium`")
    st.stop()

# Sidebar credentials
st.sidebar.header("🔐 Credentials & Config")
st.sidebar.warning("Prefer env vars. Rotate shared keys!")

client_id = st.sidebar.text_input("OAuth Client ID / API Key", value=os.getenv("VERIZON_CLIENT_ID", ""))
client_secret = st.sidebar.text_input("OAuth Client Secret", value=os.getenv("VERIZON_CLIENT_SECRET", ""), type="password")
vz_token = st.sidebar.text_input("VZ-M2M / Session Token (optional)", value=os.getenv("VERIZON_VZ_TOKEN", ""), type="password")
account_name = st.sidebar.text_input("Account Name (##########-#####)", value=os.getenv("VERIZON_ACCOUNT", ""), placeholder="e.g. 1234567890-00001")

# Apple Business Manager
st.sidebar.header("🍎 Apple Business Manager")
apple_org_id = st.sidebar.text_input(
    "Apple Organization ID",
    value=os.getenv("APPLE_ORG_ID", "1471185171984517632"),
    help="Your Apple Business Manager Organization ID (used for ADE / device enrollment)"
)

environment = st.sidebar.selectbox("Environment", ["PRODUCTION", "STAGING", "DEV"], index=0)

# Device input
st.sidebar.header("📱 Devices")
devices_text = st.sidebar.text_area(
    "Devices (one per line: id,kind,mdn)",
    value="980003420535573,imei,7892345678\n375535024300089,imei,7897654321",
    height=120,
    help="Example: IMEI or MEID, kind (imei/meid/esn), 10-digit MDN"
)

def parse_devices(text):
    devices = []
    for line in text.strip().splitlines():
        if not line.strip():
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 3:
            devices.append(DeviceInfo(id=parts[0], kind=parts[1].lower(), mdn=parts[2]))
    return devices

# Initialize client
@st.cache_resource
def get_client(cid, csecret, vtoken, env_name):
    oauth = ThingspaceOauthCredentials(
        oauth_client_id=cid,
        oauth_client_secret=csecret
    )
    kwargs = {"thingspace_oauth_credentials": oauth, "environment": getattr(Environment, env_name)}
    if vtoken:
        kwargs["vz_m2m_token_credentials"] = VZM2mTokenCredentials(vz_m2m_token=vtoken)
    return VerizonClient(**kwargs)

client = None
if client_id and client_secret:
    try:
        client = get_client(client_id, client_secret, vz_token, environment)
        st.sidebar.success("Client initialized")
    except Exception as e:
        st.sidebar.error(f"Client init error: {e}")

# Main tabs
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "Live Location",
    "Location Reports / History",
    "Hyper Precise Location",
    "Map View",
    "Apple Business Manager Notes"
])

with tab1:
    st.header("🔴 Live / Current Location")
    st.info("Synchronous call for up to 20 devices. Uses current location (cache_mode=2). Requires location consent on devices.")
    if st.button("Get Live Locations", type="primary", disabled=not client or not account_name):
        devices = parse_devices(devices_text)
        if not devices:
            st.warning("No valid devices parsed.")
        else:
            with st.spinner("Requesting live locations..."):
                try:
                    body = LocationRequest(
                        account_name=account_name,
                        device_list=devices,
                        accuracy_mode=AccuracyModeEnum.ENUM_0,
                        cache_mode=CacheModeEnum.ENUM_2  # current
                    )
                    result = client.devices_locations.list_devices_locations_synchronous(body)
                    if result.is_success():
                        st.session_state["live_locations"] = result.body
                        st.success(f"Retrieved {len(result.body)} location(s)")
                        rows = []
                        for loc in result.body:
                            pd_data = loc.pd or {}
                            err = loc.error or {}
                            rows.append({
                                "MDN/MSID": loc.msid,
                                "Lat": pd_data.get("x") or pd_data.get("X"),
                                "Lon": pd_data.get("y") or pd_data.get("Y"),
                                "Radius (m)": pd_data.get("radius"),
                                "Time": pd_data.get("time"),
                                "Error": err.get("type") or err.get("info") or ""
                            })
                        st.dataframe(pd.DataFrame(rows))
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

with tab2:
    st.header("📊 Location Reports (History-style)")
    st.markdown("""
    Create an asynchronous location report, then poll status and retrieve results.
    Useful for bulk devices or collecting location snapshots over time (store results yourself for true history).
    """)
    col1, col2 = st.columns(2)
    with col1:
        if st.button("Create Location Report", disabled=not client or not account_name):
            devices = parse_devices(devices_text)
            if devices:
                with st.spinner("Creating report..."):
                    try:
                        body = LocationRequest(
                            account_name=account_name,
                            device_list=devices,
                            accuracy_mode=AccuracyModeEnum.ENUM_0,
                            cache_mode=CacheModeEnum.ENUM_1
                        )
                        result = client.devices_locations.create_location_report(body)
                        if result.is_success():
                            st.session_state["report_txid"] = result.body.txid
                            st.session_state["report_status"] = result.body.status
                            st.success(f"Report queued. TXID: {result.body.txid}")
                        else:
                            st.error(result.errors)
                    except Exception as e:
                        st.exception(e)
    with col2:
        txid = st.session_state.get("report_txid", "")
        if txid and st.button("Check Status & Retrieve"):
            with st.spinner("Checking status..."):
                try:
                    status_res = client.devices_locations.get_location_report_status(account_name, txid)
                    if status_res.is_success():
                        st.write(f"Status: **{status_res.body.status}**")
                        if status_res.body.status in ["COMPLETED", "DONE", "SUCCESS"]:
                            report = client.devices_locations.retrieve_location_report(account_name, txid, 0)
                            if report.is_success():
                                st.session_state["report_locations"] = report.body
                                st.success("Report retrieved")
                                locs = report.body.dev_location_list or []
                                rows = []
                                for loc in locs:
                                    pd_data = loc.pd or {}
                                    err = loc.error or {}
                                    rows.append({
                                        "MDN": loc.msid,
                                        "Lat": pd_data.get("x"),
                                        "Lon": pd_data.get("y"),
                                        "Radius": pd_data.get("radius"),
                                        "Time": pd_data.get("time"),
                                        "Error": err.get("type") or ""
                                    })
                                st.dataframe(pd.DataFrame(rows))
                            else:
                                st.error(report.errors)
                    else:
                        st.error(status_res.errors)
                except Exception as e:
                    st.exception(e)

with tab3:
    st.header("🎯 Hyper Precise Location (Bullseye / RTK)")
    st.markdown("""
    Centimeter-level / sub-meter accuracy using Verizon’s RTK reference network.
    Requires RTK-capable certified devices and an HPL subscription on the account.
    """)

    hpl_imei = st.text_input("IMEI for HPL operations", value="", placeholder="15-digit IMEI", key="hpl_imei")

    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Device Status")
        if st.button("Get HPL Status", disabled=not client or not account_name or not hpl_imei):
            with st.spinner("Checking Bullseye status..."):
                try:
                    result = client.device_service_management.get_device_hyper_precise_status(
                        imei=hpl_imei,
                        account_number=account_name
                    )
                    if result.is_success():
                        st.json(result.body.to_dict() if hasattr(result.body, "to_dict") else str(result.body))
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

        enable_flag = st.checkbox("Enable Bullseye", value=True)
        if st.button("Update HPL Status", disabled=not client or not account_name or not hpl_imei):
            with st.spinner("Updating..."):
                try:
                    body = BullseyeServiceRequest(
                        account_number=account_name,
                        device_list=[
                            DeviceServiceRequest(
                                imei=hpl_imei,
                                bullseye_enable=HplBullseyeEnable(bullseye_enable=enable_flag)
                            )
                        ]
                    )
                    result = client.device_service_management.update_device_hyper_precise_status(body)
                    if result.is_success():
                        st.success("Update succeeded")
                        st.json(result.body.to_dict() if hasattr(result.body, "to_dict") else str(result.body))
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

    with col_b:
        st.subheader("Callbacks (BullseyeReporting)")
        if st.button("List Registered Callbacks", disabled=not client or not account_name):
            with st.spinner("Listing..."):
                try:
                    result = client.hyper_precise_location_callbacks.list_registered_callbacks(account_name)
                    if result.is_success():
                        st.json([c.to_dict() if hasattr(c, "to_dict") else str(c) for c in (result.body or [])])
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

        cb_url = st.text_input("Callback URL", value="https://your-server.example.com/hpl-callback", key="cb_url")
        if st.button("Register Callback", disabled=not client or not account_name or not cb_url):
            with st.spinner("Registering..."):
                try:
                    body = HyperPreciseLocationCallback(name="BullseyeReporting", url=cb_url)
                    result = client.hyper_precise_location_callbacks.register_callback(account_name, body)
                    if result.is_success():
                        st.success("Callback registered")
                        st.json(result.body.to_dict() if hasattr(result.body, "to_dict") else str(result.body))
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

        if st.button("Deregister Callback", disabled=not client or not account_name):
            with st.spinner("Deregistering..."):
                try:
                    result = client.hyper_precise_location_callbacks.deregister_callback(account_name, "BullseyeReporting")
                    if result.is_success():
                        st.success("Callback deregistered")
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

    st.subheader("Session & Usage Reports")
    report_col1, report_col2 = st.columns(2)
    with report_col1:
        st.markdown("**Aggregated report** (sync, max ~10 devices)")
        agg_imeis = st.text_area("IMEIs (one per line)", value=hpl_imei or "", height=80, key="agg_imeis")
        days_back = st.number_input("Days back", min_value=1, max_value=180, value=7, key="days_back")
        if st.button("Get Aggregated Report (Sync)", disabled=not client or not account_name):
            imei_list = [i.strip() for i in agg_imeis.splitlines() if i.strip()][:10]
            if imei_list:
                end = datetime.utcnow()
                start = end - timedelta(days=days_back)
                with st.spinner("Generating report..."):
                    try:
                        body = AggregateSessionReportRequest(
                            account_number=account_name,
                            imei=imei_list,
                            start_date=start.isoformat() + "Z",
                            end_date=end.isoformat() + "Z",
                            no_session_flag=False
                        )
                        result = client.device_reports.calculate_aggregated_report_synchronous(body)
                        if result.is_success():
                            st.success("Report ready")
                            st.json(result.body.to_dict() if hasattr(result.body, "to_dict") else str(result.body))
                        else:
                            st.error(result.errors)
                    except Exception as e:
                        st.exception(e)

    with report_col2:
        st.markdown("**Single-device sessions report**")
        sess_imei = st.text_input("IMEI", value=hpl_imei, key="sess_imei")
        if st.button("Get Sessions Report", disabled=not client or not account_name or not sess_imei):
            end = datetime.utcnow()
            start = end - timedelta(days=7)
            with st.spinner("Fetching sessions..."):
                try:
                    body = SessionReportRequest(
                        account_number=account_name,
                        imei=sess_imei,
                        start_date=start.isoformat() + "Z",
                        end_date=end.isoformat() + "Z",
                        duration_low=0,
                        duration_high=0
                    )
                    result = client.device_reports.get_sessions_report(body)
                    if result.is_success():
                        st.success("Sessions retrieved")
                        st.json(result.body.to_dict() if hasattr(result.body, "to_dict") else str(result.body))
                    else:
                        st.error(result.errors)
                except Exception as e:
                    st.exception(e)

    st.info("For large device sets use the asynchronous aggregated report endpoint and register a BullseyeReporting callback to receive results.")

with tab4:
    st.header("🗺️ Map Visualization")
    locations = st.session_state.get("live_locations") or []
    if not locations and "report_locations" in st.session_state:
        report = st.session_state["report_locations"]
        locations = report.dev_location_list or []

    if locations:
        valid_points = []
        for loc in locations:
            pd_data = getattr(loc, "pd", None) or {}
            lat = pd_data.get("x") or pd_data.get("X")
            lon = pd_data.get("y") or pd_data.get("Y")
            if lat and lon:
                try:
                    valid_points.append((float(lat), float(lon), getattr(loc, "msid", "Unknown")))
                except:
                    pass
        if valid_points:
            center = valid_points[0][:2]
            m = folium.Map(location=center, zoom_start=10)
            for lat, lon, label in valid_points:
                folium.Marker([lat, lon], popup=label, tooltip=label).add_to(m)
            st_folium(m, width=800, height=500)
        else:
            st.info("No valid lat/lon in results yet.")
    else:
        st.info("Run a live location or report first to see the map.")

with tab5:
    st.header("🍎 Apple Business Manager Notes")
    st.markdown(f"""
    The **sdksio-verizon-apis-sdk** is primarily for **Verizon ThingSpace IoT / Connectivity Management APIs** (device activation, diagnostics, location, software management via OMA-DM/LWM2M, etc.).

    **Apple Business Manager (ABM)** is Apple’s platform for automated device enrollment (ADE), app distribution, and MDM for Apple devices (iPhone, iPad, Mac).

    ### Your Apple Organization ID
    **`{apple_org_id}`**

    Use this Organization ID when configuring Automated Device Enrollment (ADE) servers, MDM tokens, or Verizon’s Mobile Device Enrollment (MDE) program.

    ### How they relate
    - Verizon offers a **Mobile Device Enrollment (MDE)** program for Apple devices purchased from Verizon that can be enrolled into your ABM / MDM.
    - Software Management in ThingSpace provides MDM-like firmware/software updates for certified IoT devices.
    - There is **no direct ABM API** inside the Verizon Python SDK.

    ### Recommendations
    1. For Apple device location / management: Use your preferred MDM (Jamf, Microsoft Intune, Workspace ONE, etc.) integrated with Apple Business Manager.
    2. For Verizon cellular IoT devices: Use this dashboard + ThingSpace APIs for location, connectivity, and software management.
    3. Hybrid: Enroll Apple devices via Verizon MDE into ABM (using Organization ID `{apple_org_id}`), then manage via your MDM; use ThingSpace for the connectivity layer.

    Official docs:
    - ThingSpace: https://thingspace.verizon.com/documentation.html
    - Device Location API: https://thingspace.verizon.com/documentation/apis/device-location.html
    - Apple Business Manager: https://business.apple.com
    - Verizon MDM / Mobile solutions: Check Verizon Business portal.
    """)

st.sidebar.markdown("---")
st.sidebar.caption(f"SDK version loaded | Time: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
st.sidebar.markdown("[ThingSpace Docs](https://thingspace.verizon.com/documentation.html) | [SDK GitHub](https://github.com/sdks-io/verizon-apis-python-sdk)")
