import os
import json
import urllib.parse

import pandas as pd
import requests
import streamlit as st

from dotenv import load_dotenv
from streamlit_folium import st_folium
import folium

# ============================================================
# Rerun Helper (for different Streamlit versions)
# ============================================================

def safe_rerun():
    """Call st.rerun if available, else fall back to experimental_rerun."""
    if hasattr(st, "rerun"):
        st.rerun()
    elif hasattr(st, "experimental_rerun"):
        st.experimental_rerun()


# ============================================================
# Config & Helpers
# ============================================================

load_dotenv()

def get_api_key():
    """
    Tries to read Ola Maps API key from Streamlit secrets,
    then from environment variable.
    """
    key = None
    # 1. Try Streamlit secrets
    try:
        key = st.secrets.get("OLA_MAP_API_KEY", None)
    except Exception:
        key = None

    # 2. Fallback: environment variable
    if not key:
        key = os.getenv("OLA_MAP_API_KEY")

    return key


def optimize_route(locations, api_key, round_trip=False):
    """
    Call Ola Maps Route Optimizer API.

    locations: list of (lat, lng)
    round_trip: bool -> passed to Ola as "true"/"false"
    returns: dict (parsed JSON) or {"error": "..."}
    """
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


def display_clean_route_info(raw_response, original_locations):
    """
    Shows a human-readable summary of the optimized route.
    Uses the Ola Maps raw response and the original location list.
    """
    if "routes" not in raw_response or not raw_response["routes"]:
        st.error("No routes found in response.")
        return

    route = raw_response["routes"][0]
    legs = route.get("legs", [])
    order = route.get("waypoint_order", [])

    # Optimized order
    if order:
        st.markdown("**📍 Optimized Visit Order (by input index):**")
        for idx, i in enumerate(order, start=1):
            lat, lng = original_locations[i]
            st.write(f"{idx}. Index {i} → ({lat}, {lng})")

    # Total distance & duration
    total_distance = sum(leg.get("distance", 0) for leg in legs)
    total_duration = sum(leg.get("duration", 0) for leg in legs)

    st.markdown("**📏 Totals:**")
    st.write(f"- Total Distance: `{round(total_distance / 1000, 2)} km`")
    st.write(f"- Total Duration: `{round(total_duration / 60, 1)} mins`")

    # Legs & step details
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
    """
    Build a Google Maps Directions URL from an ordered list of (lat, lng).
    optimized_locations: list of (lat, lng) in visit order
    """
    if len(optimized_locations) < 2:
        return None

    origin = f"{optimized_locations[0][0]},{optimized_locations[0][1]}"
    destination = f"{optimized_locations[-1][0]},{optimized_locations[-1][1]}"

    if len(optimized_locations) > 2:
        waypoints_coords = [
            f"{lat},{lng}" for (lat, lng) in optimized_locations[1:-1]
        ]
        waypoints = "|".join(waypoints_coords)
    else:
        waypoints = ""

    base_url = "https://www.google.com/maps/dir/?api=1"
    params = {
        "origin": origin,
        "destination": destination,
        "travelmode": "driving",
    }

    if waypoints:
        params["waypoints"] = waypoints

    query_str = "&".join(
        f"{key}={urllib.parse.quote_plus(value)}"
        for key, value in params.items()
    )

    return f"{base_url}&{query_str}"


# ============================================================
# Streamlit UI Setup
# ============================================================

st.set_page_config(page_title="Route Optimizer", page_icon="🗺️", layout="wide")

st.title("🗺️ Route Optimizer")

st.markdown(
    """
Design an **optimized visiting sequence** for multiple stops and then
**open the route directly in Google Maps** for live navigation (traffic, ETA, etc.).
"""
)

# ---------------- Sidebar ----------------
api_key = get_api_key()
with st.sidebar:
    st.header("⚙️ Settings")

    if api_key:
        st.success("API key found ✅")
    else:
        st.error("No Ola Maps API key.\nSet `OLA_MAP_API_KEY` in env or Streamlit secrets.")

    st.markdown("---")
    st.markdown("**Route options**")
    round_trip = st.checkbox(
        "Round trip (start and end at first location)",
        value=False,
        help="If checked, we will optimize a route that starts and ends at the first location.",
    )

    st.markdown("---")
    st.caption("Tip: Add locations in any mode, then click **Optimize Route** in the main area.")

# ---------------- Session State ----------------
if "locations_form" not in st.session_state:
    st.session_state["locations_form"] = []

if "locations_table" not in st.session_state:
    st.session_state["locations_table"] = []

if "locations_map" not in st.session_state:
    st.session_state["locations_map"] = []

if "last_map_click" not in st.session_state:
    st.session_state["last_map_click"] = None

if "route_result" not in st.session_state:
    st.session_state["route_result"] = None

if "original_locations" not in st.session_state:
    st.session_state["original_locations"] = None

if "optimized_locations" not in st.session_state:
    st.session_state["optimized_locations"] = None


# ============================================================
# 1. Location Input Section (three modes)
# ============================================================

st.markdown("## 1️⃣ Add Locations")

st.caption("Choose any input style below. You can switch between them; each mode keeps its own list.")

input_mode = st.radio(
    "Input mode",
    ["Form (one by one)", "Table editor", "Map click"],
    horizontal=True,
    help="Pick how you want to enter locations (lat,lng).",
)

# ---------- OPTION A: Form (one by one) ----------
if input_mode == "Form (one by one)":
    st.markdown("### 🧾 Add Locations One-by-One")

    col1, col2, col3 = st.columns([1, 1, 0.7])
    with col1:
        lat_input = st.text_input("Latitude", key="lat_form")
    with col2:
        lng_input = st.text_input("Longitude", key="lng_form")
    with col3:
        st.write("")  # spacing
        st.write("")  # spacing
        if st.button("➕ Add", use_container_width=True):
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
                if st.button("❌", key=f"del_form_{idx}", help="Remove this point"):
                    st.session_state["locations_form"].pop(idx - 1)
                    safe_rerun()

        if st.button("🧹 Clear all (Form locations)"):
            st.session_state["locations_form"] = []
            safe_rerun()
    else:
        st.info("No locations added yet in Form mode.")

# ---------- OPTION B: Table Editor ----------
elif input_mode == "Table editor":
    st.markdown("### 📊 Edit Locations in a Table")

    # Prepare initial data
    if st.session_state["locations_table"]:
        df = pd.DataFrame(
            [{"lat": lat, "lng": lng} for lat, lng in st.session_state["locations_table"]]
        )
    else:
        # Seed with one blank editable row
        df = pd.DataFrame([{"lat": "", "lng": ""}])

    edited_df = st.data_editor(
        df,
        num_rows="dynamic",   # allow row add/remove
        key="table_editor"
    )

    # Convert edited rows back to coordinates
    new_list = []
    for _, row in edited_df.iterrows():
        lat_val = str(row.get("lat", "")).strip()
        lng_val = str(row.get("lng", "")).strip()

        # Ignore empty rows
        if lat_val == "" or lng_val == "":
            continue

        try:
            lat = float(lat_val)
            lng = float(lng_val)
            new_list.append((lat, lng))
        except:
            pass  # ignore invalid entries

    st.session_state["locations_table"] = new_list

    if new_list:
        st.markdown("#### Current Locations (Table mode)")
        for i, (lat, lng) in enumerate(new_list, start=1):
            st.write(f"{i}. ({lat}, {lng})")
    else:
        st.info("Add rows above to define locations.")

# ---------- OPTION C: Map Click ----------
elif input_mode == "Map click":
    st.markdown("### 🗺️ Click on Map to Add Locations")

    st.caption("Click on the map to add locations. Points will be added in the order you click.")

    # Default map center (e.g., Mumbai)
    default_center = (19.0760, 72.8777)

    if st.session_state["locations_map"]:
        # Center on last added point
        center_lat, center_lng = st.session_state["locations_map"][-1]
    else:
        center_lat, center_lng = default_center

    m = folium.Map(location=[center_lat, center_lng], zoom_start=11)

    # Add existing markers
    for (lat, lng) in st.session_state["locations_map"]:
        folium.Marker(location=[lat, lng]).add_to(m)

    map_data = st_folium(m, height=400, width=900, key="map_widget")

    # Handle clicks
    if map_data and map_data.get("last_clicked") is not None:
        click = map_data["last_clicked"]
        lat_clicked = click["lat"]
        lng_clicked = click["lng"]
        click_tuple = (lat_clicked, lng_clicked)

        # Avoid adding same click repeatedly on rerun
        if st.session_state["last_map_click"] != click_tuple:
            st.session_state["locations_map"].append(click_tuple)
            st.session_state["last_map_click"] = click_tuple
            safe_rerun()

    if st.session_state["locations_map"]:
        st.markdown("#### Current Locations (Map mode)")
        for idx, (lat, lng) in enumerate(st.session_state["locations_map"], start=1):
            st.write(f"{idx}. ({lat:.6f}, {lng:.6f})")

        if st.button("🧹 Clear all (Map locations)"):
            st.session_state["locations_map"] = []
            st.session_state["last_map_click"] = None
            safe_rerun()
    else:
        st.info("Click on the map above to add locations.")


# ============================================================
# Build Active Locations Based on Mode
# ============================================================

def get_active_locations():
    if input_mode == "Form (one by one)":
        return st.session_state["locations_form"]
    elif input_mode == "Table editor":
        return st.session_state["locations_table"]
    elif input_mode == "Map click":
        return st.session_state["locations_map"]
    return []


# ============================================================
# 2. Optimize Button + Result Handling
# ============================================================

st.markdown("## 2️⃣ Optimize My Route")

col_opt_btn, col_info = st.columns([1, 3])

with col_opt_btn:
    clicked_optimize = st.button("🚀 Optimize Route", use_container_width=True)

with col_info:
    st.caption(
        "Uses Route Optimizer to compute the best visit order. "
        "Requires at least 2 locations."
    )

if clicked_optimize:
    locations = get_active_locations()

    if not api_key:
        st.error("Missing Ola Maps API key. Cannot call the API.")
    elif len(locations) < 2:
        st.error("Please provide at least 2 locations in the selected input mode.")
    else:
        with st.spinner("Calling Maps Route Optimizer..."):
            result = optimize_route(locations, api_key, round_trip=round_trip)

        if "error" in result:
            st.error(result["error"])
        else:
            st.success("Route optimization successful ✅")
            st.session_state["route_result"] = result
            st.session_state["original_locations"] = locations

            # Build optimized_locations immediately (for Google Maps link)
            route = result["routes"][0]
            order = route.get("waypoint_order", [])

            if order:
                optimized_locations = [locations[i] for i in order]
            else:
                # fallback: keep same order
                optimized_locations = locations

            st.session_state["optimized_locations"] = optimized_locations

# ============================================================
# 3. Route Summary + Google Maps + Details
# ============================================================

st.markdown("## 3️⃣ Route Summary & Actions")

if st.session_state["optimized_locations"] and st.session_state["route_result"]:
    optimized_locations = st.session_state["optimized_locations"]
    gmaps_url = build_google_maps_url(optimized_locations)

    col_left, col_right = st.columns([2, 1])

    # Left: summary + list
    with col_left:
        st.markdown("### 📍 Optimized Visit Order")
        for idx, (lat, lng) in enumerate(optimized_locations, start=1):
            st.write(f"{idx}. ({lat}, {lng})")

    # Right: Google Maps link
    with col_right:
        st.markdown("### 🧭 Navigate")
        if gmaps_url:
            st.link_button("Open in Google Maps", gmaps_url, use_container_width=True)
            st.caption("Opens Google Maps with this optimized route for live navigation.")
        else:
            st.error("Could not build Google Maps URL.")

    # Turn-by-turn details in an expander
    st.markdown("---")
    with st.expander("🔍 View Turn-by-Turn Directions & Full Route Details", expanded=False):
        display_clean_route_info(
            st.session_state["route_result"],
            st.session_state["original_locations"],
        )
else:
    st.caption("Optimize a route first to see the summary, navigation link, and detailed directions.")
