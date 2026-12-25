import os
import json
import urllib.parse
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

from dotenv import load_dotenv
from streamlit_folium import st_folium
import folium

# ============================================================
# Rerun Helper
# ============================================================

def safe_rerun():
    if hasattr(st, "rerun"):
        st.rerun()
    elif hasattr(st, "experimental_rerun"):
        st.experimental_rerun()

# ============================================================
# Config & Helpers
# ============================================================

load_dotenv()

def get_api_key():
    key = None
    try:
        key = st.secrets.get("OLA_MAP_API_KEY", None)
    except Exception:
        key = None

    if not key:
        key = os.getenv("OLA_MAP_API_KEY")
    return key


def optimize_route(locations, api_key, round_trip=False):
    locations_str = "|".join(f"{lat},{lng}" for lat, lng in locations)

    url = "https://api.olamaps.io/routing/v1/routeOptimizer"
    params = {
        "locations": locations_str,
        "source": "first",
        "destination": "last",
        "round_trip": "true" if round_trip else "false",
        "mode": "driving",
        "steps": "true",
        "overview": "full",
        "language": "en",
        "api_key": api_key,
    }

    try:
        response = requests.post(url, params=params, timeout=20)
    except Exception as e:
        return {"error": f"Request failed: {e}"}

    if response.status_code != 200:
        return {"error": f"HTTP {response.status_code}: {response.text}"}

    try:
        return response.json()
    except json.JSONDecodeError:
        return {"error": f"Failed to parse JSON: {response.text[:300]}"}
    
def clean_and_limit_locations(locations, max_points=25):
    # 1) Range filter + float conversion
    cleaned = []
    for lat, lng in locations:
        try:
            lat = float(lat)
            lng = float(lng)
        except:
            continue
        if -90 <= lat <= 90 and -180 <= lng <= 180:
            cleaned.append((lat, lng))

    # 2) Deduplicate (keep order)
    seen = set()
    deduped = []
    for p in cleaned:
        if p not in seen:
            deduped.append(p)
            seen.add(p)

    # 3) Limit
    if len(deduped) > max_points:
        return deduped[:max_points], len(deduped) - max_points
    return deduped, 0


def display_clean_route_info(raw_response, original_locations):
    if "routes" not in raw_response or not raw_response["routes"]:
        st.error("No routes found in response.")
        return

    route = raw_response["routes"][0]
    legs = route.get("legs", [])
    order = route.get("waypoint_order", [])

    if order:
        st.markdown("**📍 Optimized Visit Order (by input index):**")
        for idx, i in enumerate(order, start=1):
            lat, lng = original_locations[i]
            st.write(f"{idx}. Index {i} → ({lat}, {lng})")

    total_distance = sum(leg.get("distance", 0) for leg in legs)
    total_duration = sum(leg.get("duration", 0) for leg in legs)

    st.markdown("**📏 Totals:**")
    st.write(f"- Total Distance: `{round(total_distance / 1000, 2)} km`")
    st.write(f"- Total Duration: `{round(total_duration / 60, 1)} mins`")

    for leg_index, leg in enumerate(legs, start=1):
        st.markdown("---")
        st.markdown(f"### 🚗 Leg {leg_index}")
        st.write(f"**From:** {leg.get('start_address')}")
        st.write(f"**To:** {leg.get('end_address')}")
        st.write(f"**Distance:** {leg.get('readable_distance')}")
        st.write(f"**Duration:** {leg.get('readable_duration')}")

        st.markdown("**🧭 Turn-by-turn:**")
        for step_index, step in enumerate(leg.get("steps", []), start=1):
            instr = step.get("instructions")
            dist = step.get("readable_distance")
            dur = step.get("readable_duration")
            st.write(f"{step_index}. {instr} ({dist}, {dur})")


def build_google_maps_url(optimized_locations):
    if len(optimized_locations) < 2:
        return None

    origin = f"{optimized_locations[0][0]},{optimized_locations[0][1]}"
    destination = f"{optimized_locations[-1][0]},{optimized_locations[-1][1]}"

    waypoints = ""
    if len(optimized_locations) > 2:
        waypoints = "|".join([f"{lat},{lng}" for (lat, lng) in optimized_locations[1:-1]])

    base_url = "https://www.google.com/maps/dir/?api=1"
    params = {"origin": origin, "destination": destination, "travelmode": "driving"}
    if waypoints:
        params["waypoints"] = waypoints

    query_str = "&".join(
        f"{key}={urllib.parse.quote_plus(value)}"
        for key, value in params.items()
    )
    return f"{base_url}&{query_str}"


def clear_current_route():
    st.session_state["route_result"] = None
    st.session_state["original_locations"] = None
    st.session_state["optimized_locations"] = None
    st.session_state["last_missing_summary"] = None


def push_to_history(employee_id, employee_name, optimized_locations, google_url, raw_result, missing_summary=None):
    if "route_history" not in st.session_state:
        st.session_state["route_history"] = []

    st.session_state["route_history"].insert(
        0,
        {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "employee_id": str(employee_id),
            "employee_name": str(employee_name),
            "stops_count": len(optimized_locations),
            "optimized_sequence": " -> ".join([f"({lat},{lng})" for lat, lng in optimized_locations]),
            "google_maps_url": google_url or "",
            "missing_summary": missing_summary or {},
            "raw_result": raw_result,
        },
    )

# ============================================================
# CSV parsing helpers (your file columns)
# ============================================================

def detect_employee_columns(df):
    cols_lower = {c.lower(): c for c in df.columns}
    id_candidates = ["employee_id", "emp_id", "id", "fsp_user_id", "user_id"]
    name_candidates = ["employee_name", "emp_name", "name", "fsp_first_name", "first_name"]

    id_col = None
    name_col = None
    for c in id_candidates:
        if c in cols_lower:
            id_col = cols_lower[c]
            break
    for c in name_candidates:
        if c in cols_lower:
            name_col = cols_lower[c]
            break

    return id_col, name_col


def detect_lat_lng_columns(df):
    cols_lower = {c.lower(): c for c in df.columns}
    lat_col = cols_lower.get("latitude")
    lng_col = cols_lower.get("longitude")
    return lat_col, lng_col


def get_employee_locations_from_csv(df, employee_id, id_col, lat_col, lng_col):
    """
    Returns:
      valid_locations: list[(lat,lng)]
      missing_rows_df: rows where lat/lng missing/invalid
      used_rows_df: rows used
    """
    df_emp = df[df[id_col].astype(str).str.strip() == str(employee_id).strip()].copy()
    if df_emp.empty:
        return [], pd.DataFrame(), pd.DataFrame()

    # convert to numeric; invalid becomes NaN
    df_emp[lat_col] = pd.to_numeric(df_emp[lat_col], errors="coerce")
    df_emp[lng_col] = pd.to_numeric(df_emp[lng_col], errors="coerce")

    used = df_emp.dropna(subset=[lat_col, lng_col]).copy()
    missing = df_emp[df_emp[[lat_col, lng_col]].isna().any(axis=1)].copy()

    valid_locations = list(zip(used[lat_col].tolist(), used[lng_col].tolist()))
    return valid_locations, missing, used


def build_missing_summary(missing_df):
    """
    Short summary of missing points:
    - count
    - identifiers if present (FARM_CODE/LOC_CODE/BLOCK_NAME etc)
    """
    if missing_df is None or missing_df.empty:
        return {"missing_count": 0, "examples": []}

    candidate_cols = []
    for c in ["FARM_CODE", "LOC_CODE", "BLOCK_CODE", "BLOCK_NAME", "FARM_NO", "VILLAGE", "ADDRESS"]:
        if c in missing_df.columns:
            candidate_cols.append(c)

    examples = []
    # take first 10 missing rows
    sample = missing_df.head(10)
    for idx, row in sample.iterrows():
        if candidate_cols:
            info = {c: row.get(c) for c in candidate_cols}
            examples.append(info)
        else:
            examples.append({"row_index": int(idx)})

    return {
        "missing_count": int(len(missing_df)),
        "examples": examples
    }

# ============================================================
# Streamlit UI Setup
# ============================================================

st.set_page_config(page_title="Route Optimizer", page_icon="🗺️", layout="wide")
st.title("🗺️ Route Optimizer")

api_key = get_api_key()

# ============================================================
# Session State Init
# ============================================================

if "route_history" not in st.session_state:
    st.session_state["route_history"] = []

if "route_result" not in st.session_state:
    st.session_state["route_result"] = None

if "original_locations" not in st.session_state:
    st.session_state["original_locations"] = None

if "optimized_locations" not in st.session_state:
    st.session_state["optimized_locations"] = None

if "last_missing_summary" not in st.session_state:
    st.session_state["last_missing_summary"] = None

# manual locations
if "locations_form" not in st.session_state:
    st.session_state["locations_form"] = []
if "locations_table" not in st.session_state:
    st.session_state["locations_table"] = []
if "locations_map" not in st.session_state:
    st.session_state["locations_map"] = []
if "last_map_click" not in st.session_state:
    st.session_state["last_map_click"] = None

# employee identity
if "employee_confirmed" not in st.session_state:
    st.session_state["employee_confirmed"] = False
if "employee_confirmed_mode" not in st.session_state:
    st.session_state["employee_confirmed_mode"] = None
if "employee_id" not in st.session_state:
    st.session_state["employee_id"] = ""
if "employee_name" not in st.session_state:
    st.session_state["employee_name"] = ""

# Maximum number of stops sent to Ola (helps avoid rejection for large waypoint counts)
MAX_POINTS = 25

# ============================================================
# Sidebar
# ============================================================

with st.sidebar:
    st.header("⚙️ Settings")

    if api_key:
        st.success("API key found ✅")
    else:
        st.error("No Ola Maps API key.\nSet `OLA_MAP_API_KEY` in env or Streamlit secrets.")

    st.markdown("---")
    round_trip = st.checkbox("Round trip (start and end at first location)", value=False)

    st.markdown("---")
    st.markdown("### ▶️ Actions")
    show_details = st.checkbox("🔍 Show Route Details", value=False)
    show_history = st.checkbox("🕘 View History", value=False)

    c1, c2 = st.columns(2)
    with c1:
        if st.button("🧹 Clear History", width="stretch"):
            st.session_state["route_history"] = []
            safe_rerun()
    with c2:
        if st.button("🧽 Clear Current", width="stretch"):
            clear_current_route()
            safe_rerun()

# ============================================================
# STEP 1: Employee Mode
# ============================================================

st.markdown("## 1️⃣ Choose Workflow")

mode = st.radio(
    "How do you want to generate routes?",
    ["Upload CSV (auto locations per employee)", "Enter employee manually (manual locations)"],
    horizontal=True,
)

# reset employee confirmation if mode changes
if st.session_state["employee_confirmed_mode"] != mode:
    st.session_state["employee_confirmed"] = False
    st.session_state["employee_confirmed_mode"] = mode
    clear_current_route()

# ============================================================
# MODE A: CSV Upload (AUTO locations)
# ============================================================

if mode == "Upload CSV (auto locations per employee)":
    st.markdown("### Upload CSV → Select Employee → Optimize")

    uploaded = st.file_uploader("Upload CSV", type=["csv"])
    if uploaded is None:
        st.info("Upload a CSV that contains Employee ID/Name and Latitude/Longitude columns.")
        st.stop()

    try:
        df = pd.read_csv(uploaded)
    except Exception as e:
        st.error(f"Could not read CSV: {e}")
        st.stop()

    id_col, name_col = detect_employee_columns(df)
    lat_col, lng_col = detect_lat_lng_columns(df)

    if not id_col or not name_col:
        st.error("Could not auto-detect columns. Please ensure CSV has ID and Name columns.")
        st.write("Detected columns:")
        st.write(list(df.columns))
        st.stop()

    if not lat_col or not lng_col:
        st.error("Could not find Latitude/Longitude columns in CSV.")
        st.write("Detected columns:")
        st.write(list(df.columns))
        st.stop()

    st.success(f"Detected: ID=`{id_col}`, Name=`{name_col}`, Lat=`{lat_col}`, Lng=`{lng_col}`")

    # Employee selection dropdown
    df_pick = df[[id_col, name_col]].dropna().drop_duplicates()
    df_pick[id_col] = df_pick[id_col].astype(str)
    df_pick[name_col] = df_pick[name_col].astype(str)

    selection = st.selectbox(
        "Select employee",
        df_pick.apply(lambda r: f"{r[name_col]} ({r[id_col]})", axis=1).tolist()
    )

    # Confirm employee
    if st.button("✅ Confirm selected employee", width="stretch"):
        try:
            name_part = selection.rsplit("(", 1)[0].strip()
            id_part = selection.rsplit("(", 1)[1].replace(")", "").strip()
        except Exception:
            st.error("Could not parse selection.")
            st.stop()

        st.session_state["employee_id"] = id_part
        st.session_state["employee_name"] = name_part
        st.session_state["employee_confirmed"] = True
        clear_current_route()
        safe_rerun()

    if not st.session_state["employee_confirmed"]:
        st.warning("Confirm an employee to optimize route for them.")
        st.stop()

    st.success(f"Employee confirmed: **{st.session_state['employee_name']}** (ID: `{st.session_state['employee_id']}`)")

    # Extract employee locations
    locations, missing_df, used_df = get_employee_locations_from_csv(
        df,
        st.session_state["employee_id"],
        id_col=id_col,
        lat_col=lat_col,
        lng_col=lng_col
    )

    missing_summary = build_missing_summary(missing_df)
    st.session_state["last_missing_summary"] = missing_summary

    st.markdown("### Employee Locations Found")
    st.write(f"✅ Valid coordinates found: **{len(locations)}**")
    st.write(f"⚠️ Missing/invalid coordinates ignored: **{missing_summary['missing_count']}**")

    if len(locations) < 2:
        st.error("Need at least 2 valid coordinates for route optimization for this employee.")
        st.stop()

    # Optimize (CSV mode)
    if st.button("🚀 Optimize Route for this employee", width="stretch"):
        if not api_key:
            st.error("Missing Ola Maps API key.")
        else:
            locations_clean, trimmed = clean_and_limit_locations(locations, max_points=MAX_POINTS)
            st.write(f"✅ Using {len(locations_clean)} points for optimization.")
            if trimmed > 0:
                st.warning(f"⚠️ {trimmed} extra points were not sent because Ola may reject large waypoint counts. Try optimizing in batches.")

            if len(locations_clean) < 2:
                st.error("Need at least 2 valid locations after cleaning.")
            else:
                with st.spinner("Calling Maps Route Optimizer..."):
                    result = optimize_route(locations_clean, api_key, round_trip=round_trip)

                if "error" in result:
                    st.error(result["error"])
                else:
                    st.success("Route optimization successful ✅")
                    st.session_state["route_result"] = result
                    st.session_state["original_locations"] = locations_clean

                    route = result["routes"][0]
                    order = route.get("waypoint_order", [])
                    optimized_locations = [locations_clean[i] for i in order] if order else locations_clean
                    st.session_state["optimized_locations"] = optimized_locations

                    gmaps_url = build_google_maps_url(optimized_locations)

                    push_to_history(
                        employee_id=st.session_state["employee_id"],
                        employee_name=st.session_state["employee_name"],
                        optimized_locations=optimized_locations,
                        google_url=gmaps_url,
                        raw_result=result,
                        missing_summary=missing_summary
                    )

                    safe_rerun()

# ============================================================
# MODE B: Manual Employee + Manual Locations
# ============================================================

else:
    st.markdown("### Enter Employee → Add Locations → Optimize")

    col1, col2, col3 = st.columns([1, 1, 0.6])
    with col1:
        manual_id = st.text_input("Employee ID", value=st.session_state["employee_id"])
    with col2:
        manual_name = st.text_input("Employee Name", value=st.session_state["employee_name"])
    with col3:
        st.write("")
        st.write("")
        if st.button("✅ Confirm", width="stretch"):
            if not manual_id.strip() or not manual_name.strip():
                st.error("Please enter both Employee ID and Name.")
            else:
                st.session_state["employee_id"] = manual_id.strip()
                st.session_state["employee_name"] = manual_name.strip()
                st.session_state["employee_confirmed"] = True
                clear_current_route()
                safe_rerun()

    if not st.session_state["employee_confirmed"]:
        st.warning("Please confirm employee to continue.")
        st.stop()

    st.success(f"Employee confirmed: **{st.session_state['employee_name']}** (ID: `{st.session_state['employee_id']}`)")

    # Manual Location Input UI
    st.markdown("## 2️⃣ Add Locations")

    input_mode = st.radio(
        "Location input mode",
        ["Form (one by one)", "Table editor", "Map click"],
        horizontal=True
    )

    if input_mode == "Form (one by one)":
        st.markdown("### 🧾 Add Locations One-by-One")

        c1, c2, c3 = st.columns([1, 1, 0.7])
        with c1:
            lat_input = st.text_input("Latitude", key="lat_form")
        with c2:
            lng_input = st.text_input("Longitude", key="lng_form")
        with c3:
            st.write("")
            st.write("")
            if st.button("➕ Add", width="stretch"):
                try:
                    lat = float(lat_input.strip())
                    lng = float(lng_input.strip())
                    st.session_state["locations_form"].append((lat, lng))
                except Exception:
                    st.error("Invalid lat/lng. Please enter numeric values.")

        if st.session_state["locations_form"]:
            st.markdown("#### Current Locations (Form mode)")
            for idx, (lat, lng) in enumerate(st.session_state["locations_form"], start=1):
                cols = st.columns([4, 1])
                with cols[0]:
                    st.write(f"{idx}. ({lat}, {lng})")
                with cols[1]:
                    if st.button("❌", key=f"del_form_{idx}", width="stretch"):
                        st.session_state["locations_form"].pop(idx - 1)
                        safe_rerun()

            if st.button("🧹 Clear all (Form locations)", width="stretch"):
                st.session_state["locations_form"] = []
                clear_current_route()
                safe_rerun()
        else:
            st.info("No locations added yet.")

    elif input_mode == "Table editor":
        st.markdown("### 📊 Edit Locations in a Table")

        if st.session_state["locations_table"]:
            df_loc = pd.DataFrame([{"lat": lat, "lng": lng} for lat, lng in st.session_state["locations_table"]])
        else:
            df_loc = pd.DataFrame([{"lat": "", "lng": ""}])

        edited_df = st.data_editor(df_loc, num_rows="dynamic", key="table_editor")

        new_list = []
        for _, row in edited_df.iterrows():
            lat_val = str(row.get("lat", "")).strip()
            lng_val = str(row.get("lng", "")).strip()
            if lat_val == "" or lng_val == "":
                continue
            try:
                new_list.append((float(lat_val), float(lng_val)))
            except:
                pass

        st.session_state["locations_table"] = new_list

        if new_list:
            st.markdown("#### Current Locations (Table mode)")
            for i, (lat, lng) in enumerate(new_list, start=1):
                st.write(f"{i}. ({lat}, {lng})")

            if st.button("🧹 Clear all (Table locations)", width="stretch"):
                st.session_state["locations_table"] = []
                clear_current_route()
                safe_rerun()
        else:
            st.info("Add rows above to define locations.")

    else:
        st.markdown("### 🗺️ Click on Map to Add Locations")
        default_center = (19.0760, 72.8777)

        if st.session_state["locations_map"]:
            center_lat, center_lng = st.session_state["locations_map"][-1]
        else:
            center_lat, center_lng = default_center

        m = folium.Map(location=[center_lat, center_lng], zoom_start=11)

        for (lat, lng) in st.session_state["locations_map"]:
            folium.Marker(location=[lat, lng]).add_to(m)

        map_data = st_folium(m, height=420, width=950, key="map_widget")

        if map_data and map_data.get("last_clicked") is not None:
            click = map_data["last_clicked"]
            click_tuple = (click["lat"], click["lng"])
            if st.session_state["last_map_click"] != click_tuple:
                st.session_state["locations_map"].append(click_tuple)
                st.session_state["last_map_click"] = click_tuple
                safe_rerun()

        if st.session_state["locations_map"]:
            st.markdown("#### Current Locations (Map mode)")
            for idx, (lat, lng) in enumerate(st.session_state["locations_map"], start=1):
                st.write(f"{idx}. ({lat:.6f}, {lng:.6f})")

            if st.button("🧹 Clear all (Map locations)", width="stretch"):
                st.session_state["locations_map"] = []
                st.session_state["last_map_click"] = None
                clear_current_route()
                safe_rerun()
        else:
            st.info("Click on the map above to add locations.")

    def get_active_locations_manual():
        if input_mode == "Form (one by one)":
            return st.session_state["locations_form"]
        if input_mode == "Table editor":
            return st.session_state["locations_table"]
        return st.session_state["locations_map"]

    st.markdown("## 3️⃣ Optimize My Route")
    if st.button("🚀 Optimize Route", width="stretch"):
        locations = get_active_locations_manual()
        if not api_key:
            st.error("Missing Ola Maps API key.")
        elif len(locations) < 2:
            st.error("Please provide at least 2 locations.")
        else:
            locations_clean, trimmed = clean_and_limit_locations(locations, max_points=MAX_POINTS)
            st.write(f"✅ Using {len(locations_clean)} points for optimization.")
            if trimmed > 0:
                st.warning(f"⚠️ {trimmed} extra points were not sent because Ola may reject large waypoint counts. Try optimizing in batches.")

            if len(locations_clean) < 2:
                st.error("Need at least 2 valid locations after cleaning.")
            else:
                with st.spinner("Calling Maps Route Optimizer..."):
                    result = optimize_route(locations_clean, api_key, round_trip=round_trip)

                if "error" in result:
                    st.error(result["error"])
                else:
                    st.success("Route optimization successful ✅")
                    st.session_state["route_result"] = result
                    st.session_state["original_locations"] = locations_clean

                    route = result["routes"][0]
                    order = route.get("waypoint_order", [])
                    optimized_locations = [locations_clean[i] for i in order] if order else locations_clean
                    st.session_state["optimized_locations"] = optimized_locations

                    gmaps_url = build_google_maps_url(optimized_locations)

                    push_to_history(
                        employee_id=st.session_state["employee_id"],
                        employee_name=st.session_state["employee_name"],
                        optimized_locations=optimized_locations,
                        google_url=gmaps_url,
                        raw_result=result,
                        missing_summary={"missing_count": 0, "examples": []},
                    )

                    safe_rerun()

# ============================================================
# Show Summary (only after optimization)
# ============================================================

if st.session_state["optimized_locations"] and st.session_state["route_result"]:
    st.markdown("## ✅ Route Summary & Actions")

    optimized_locations = st.session_state["optimized_locations"]
    gmaps_url = build_google_maps_url(optimized_locations)

    col_left, col_right = st.columns([2, 1])

    with col_left:
        st.markdown("### 📍 Optimized Visit Order")
        for idx, (lat, lng) in enumerate(optimized_locations, start=1):
            st.write(f"{idx}. ({lat}, {lng})")

        # If CSV mode, show missing summary under summary
        if st.session_state.get("last_missing_summary"):
            ms = st.session_state["last_missing_summary"]
            if ms.get("missing_count", 0) > 0:
                st.info(
                    f"⚠️ Ignored **{ms['missing_count']}** locations for this employee due to missing/invalid Latitude/Longitude."
                )
                with st.expander("See examples of missing rows"):
                    st.write(ms.get("examples", []))

    with col_right:
        st.markdown("### 🧭 Navigate")
        if gmaps_url:
            st.link_button("Open in Google Maps", gmaps_url, width="stretch")
        else:
            st.error("Could not build Google Maps URL.")

        # Download summary
        summary_df = pd.DataFrame(
            [{
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "employee_id": st.session_state["employee_id"],
                "employee_name": st.session_state["employee_name"],
                "stops_count": len(optimized_locations),
                "optimized_sequence": " -> ".join([f"({lat},{lng})" for lat, lng in optimized_locations]),
                "google_maps_url": gmaps_url or "",
            }]
        )
        st.download_button(
            "⬇️ Download Route Summary (CSV)",
            data=summary_df.to_csv(index=False).encode("utf-8"),
            file_name="route_summary.csv",
            mime="text/csv",
            width="stretch",
        )

    if show_details:
        st.markdown("---")
        st.markdown("### 🔍 Turn-by-Turn Navigation & Full Route Details")
        display_clean_route_info(
            st.session_state["route_result"],
            st.session_state["original_locations"],
        )

# ============================================================
# History (only if checkbox is on)
# ============================================================

if show_history:
    st.markdown("## 🕘 Route History")

    if not st.session_state["route_history"]:
        st.info("No history yet. Optimize a route to see entries here.")
    else:
        hist_df = pd.DataFrame(
            [
                {
                    "timestamp": h["timestamp"],
                    "employee_id": h["employee_id"],
                    "employee_name": h["employee_name"],
                    "stops_count": h["stops_count"],
                    "optimized_sequence": h["optimized_sequence"],
                    "google_maps_url": h["google_maps_url"],
                    "missing_count": (h.get("missing_summary") or {}).get("missing_count", 0),
                }
                for h in st.session_state["route_history"]
            ]
        )

        st.download_button(
            "⬇️ Download Full History (CSV)",
            data=hist_df.to_csv(index=False).encode("utf-8"),
            file_name="route_history.csv",
            mime="text/csv",
            width="stretch",
        )

        st.markdown("---")

        for idx, h in enumerate(st.session_state["route_history"]):
            with st.container(border=True):
                c1, c2 = st.columns([4, 1])
                with c1:
                    st.write(f"**{h['employee_name']}** (ID: `{h['employee_id']}`) — {h['timestamp']}")
                    st.write(f"Stops: `{h['stops_count']}`")
                    if (h.get("missing_summary") or {}).get("missing_count", 0) > 0:
                        st.caption(f"Missing/ignored: {(h.get('missing_summary') or {}).get('missing_count')} rows")
                    st.write(h["optimized_sequence"])
                    if h["google_maps_url"]:
                        st.link_button("Open in Google Maps", h["google_maps_url"], width="content")

                with c2:
                    if st.button("🗑️ Delete", key=f"del_hist_{idx}", width="stretch"):
                        st.session_state["route_history"].pop(idx)
                        safe_rerun()
