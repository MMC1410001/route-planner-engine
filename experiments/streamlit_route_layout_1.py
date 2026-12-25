import os
import json
import urllib.parse
from typing import List, Tuple

import requests
import streamlit as st
import pandas as pd


# =========  BASIC CONFIG  =========
st.set_page_config(
    page_title="Route Optimizer",
    page_icon="🗺️",
    layout="wide",
)

st.title("🗺️ Route Optimizer")
st.caption("Optimize visit order using Ola Maps and open the route in Google Maps for live navigation.")


# =========  API KEY HANDLING  =========
def get_api_key():
    """
    Tries to read Ola Maps API key from Streamlit secrets,
    then from environment variable.
    """
    key = None
    try:
        key = st.secrets.get("OLA_MAP_API_KEY", None)
    except Exception:
        key = None

    if not key:
        key = os.getenv("OLA_MAP_API_KEY")

    return key


API_KEY = get_api_key()
if not API_KEY:
    st.warning("⚠️ No Ola Maps API key found. Please set `OLA_MAP_API_KEY` in environment or Streamlit secrets.")


# =========  CORE HELPERS  =========
def optimize_route(locations: List[Tuple[float, float]], api_key: str, round_trip: bool):
    """
    Call Ola Maps Route Optimizer API.
    locations: list of (lat, lng)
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


def display_clean_route_info(raw_response, original_locations: List[Tuple[float, float]]):
    """
    Human-readable summary of the optimized route.
    """
    if "routes" not in raw_response or not raw_response["routes"]:
        st.error("No routes found in response.")
        return

    route = raw_response["routes"][0]
    legs = route.get("legs", [])
    order = route.get("waypoint_order", [])

    st.subheader("✅ Optimized Route Summary")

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


def build_google_maps_url(optimized_locations: List[Tuple[float, float]]):
    """
    Build a Google Maps Directions URL from an ordered list of (lat, lng).
    """
    if len(optimized_locations) < 2:
        return None

    origin = f"{optimized_locations[0][0]},{optimized_locations[0][1]}"
    destination = f"{optimized_locations[-1][0]},{optimized_locations[-1][1]}"

    if len(optimized_locations) > 2:
        waypoints_coords = [f"{lat},{lng}" for (lat, lng) in optimized_locations[1:-1]]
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


def parse_locations_from_text(text: str) -> List[Tuple[float, float]]:
    locs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            lat_str, lng_str = [x.strip() for x in line.split(",")]
            lat = float(lat_str)
            lng = float(lng_str)
            locs.append((lat, lng))
        except Exception:
            raise ValueError(f"Invalid line: '{line}'. Expected format: lat,lng")
    if len(locs) < 2:
        raise ValueError("Please enter at least 2 locations (start and end).")
    return locs


# =========  SESSION STATE INIT  =========
if "locations" not in st.session_state:
    st.session_state["locations"] = [
        (19.0760, 72.8777),
        (19.2183, 72.9781),
        (19.0518, 72.8341),
        (19.1676, 72.8562),
    ]

if "route_result" not in st.session_state:
    st.session_state["route_result"] = None
if "optimized_locations" not in st.session_state:
    st.session_state["optimized_locations"] = None


# =========  LAYOUT: LEFT = INPUT, RIGHT = RESULTS  =========
left_col, right_col = st.columns([1.3, 1.1])


# =========  LEFT: INPUT & SETTINGS  =========
with left_col:
    st.markdown("## 1️⃣ Locations & Settings")

    st.markdown("#### Input method")
    input_mode = st.radio(
        "How would you like to enter locations?",
        options=[
            "Quick add (one-by-one)",
            "Bulk paste (text area)",
            "Table editor",
        ],
        index=0,
        horizontal=True,
        label_visibility="collapsed",
    )

    # ---- Quick add mode ----
    if input_mode == "Quick add (one-by-one)":
        st.markdown("**Quick add a single coordinate (lat, lng)**")
        c1, c2, c3 = st.columns([1, 1, 0.6])
        with c1:
            lat_val = st.number_input("Latitude", value=19.0760, key="quick_lat")
        with c2:
            lng_val = st.number_input("Longitude", value=72.8777, key="quick_lng")
        with c3:
            st.write("")  # spacing
            if st.button("➕ Add location"):
                st.session_state["locations"].append((lat_val, lng_val))
                st.success("Location added.")
                st.rerun()

    # ---- Bulk paste mode ----
    elif input_mode == "Bulk paste (text area)":
        st.markdown("**Paste coordinates (one per line) in `lat,lng` format**")
        example = "19.0760,72.8777\n19.2183,72.9781\n19.0518,72.8341\n19.1676,72.8562"
        bulk_text = st.text_area(
            "Locations",
            value=example,
            height=150,
            key="bulk_locations",
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("📥 Replace with pasted list"):
                try:
                    locs = parse_locations_from_text(bulk_text)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state["locations"] = locs
                    st.success("Locations replaced from pasted list.")
                    st.rerun()
        with c2:
            if st.button("📎 Append pasted list"):
                try:
                    locs = parse_locations_from_text(bulk_text)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state["locations"].extend(locs)
                    st.success("Locations appended.")
                    st.rerun()

    # ---- Table editor mode ----
    else:  # "Table editor"
        st.markdown("**Edit locations in a table**")
        df = pd.DataFrame(st.session_state["locations"], columns=["lat", "lng"])
        edited_df = st.data_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            key="table_editor",
        )

        if st.button("💾 Save table as locations"):
            try:
                new_locs = [(float(r["lat"]), float(r["lng"])) for _, r in edited_df.iterrows()]
                if len(new_locs) < 2:
                    st.error("Please keep at least 2 locations (start and end).")
                else:
                    st.session_state["locations"] = new_locs
                    st.success("Locations updated from table.")
                    st.rerun()
            except Exception as e:
                st.error(f"Error reading table: {e}")

    # ---- Current locations list ----
    st.markdown("#### Current locations")
    locs = st.session_state["locations"]
    if not locs:
        st.info("No locations defined yet.")
    else:
        df_view = pd.DataFrame(
            [{"#": i, "lat": lat, "lng": lng} for i, (lat, lng) in enumerate(locs)]
        )
        st.dataframe(df_view, use_container_width=True, hide_index=True)

        c1, c2 = st.columns([1, 1])
        with c1:
            if st.button("🧹 Clear all locations"):
                st.session_state["locations"] = []
                st.session_state["route_result"] = None
                st.session_state["optimized_locations"] = None
                st.rerun()
        with c2:
            # Per-row delete buttons
            if locs:
                st.caption("Remove a specific location:")
                for idx, (lat, lng) in enumerate(locs):
                    c_del1, c_del2, c_del3 = st.columns([0.2, 0.6, 0.2])
                    with c_del1:
                        st.write(f"{idx}")
                    with c_del2:
                        st.write(f"({lat}, {lng})")
                    with c_del3:
                        if st.button("❌", key=f"del_{idx}"):
                            st.session_state["locations"].pop(idx)
                            st.rerun()

    # ---- Route settings ----
    st.markdown("---")
    st.markdown("#### Route settings")
    round_trip = st.checkbox("Make this a round trip (end at the starting point)", value=False, key="round_trip_flag")


# =========  RIGHT: OPTIMIZATION & RESULTS  =========
with right_col:
    st.markdown("## 2️⃣ Optimize & View Route")

    st.markdown("Click the button below to optimize the visit order using Ola Maps.")

    if st.button("🚀 Optimize Route"):
        if not API_KEY:
            st.error("Missing Ola Maps API key. Cannot call the API.")
        elif len(st.session_state["locations"]) < 2:
            st.error("Please define at least 2 locations before optimizing.")
        else:
            st.info("Calling Ola Maps Route Optimizer...")
            result = optimize_route(st.session_state["locations"], API_KEY, round_trip)

            if "error" in result:
                st.error(result["error"])
            else:
                st.success("Route optimization successful ✅")
                st.session_state["route_result"] = result

                route = result["routes"][0]
                order = route.get("waypoint_order", [])

                # Build optimized list
                if order:
                    optimized = [st.session_state["locations"][i] for i in order]
                else:
                    optimized = st.session_state["locations"]

                st.session_state["optimized_locations"] = optimized

    # --- Summary & Google Maps link ---
    st.markdown("### Optimized route summary")

    if st.session_state["optimized_locations"]:
        opt_locs = st.session_state["optimized_locations"]

        df_opt = pd.DataFrame(
            [{"Order": i + 1, "lat": lat, "lng": lng} for i, (lat, lng) in enumerate(opt_locs)]
        )
        st.dataframe(df_opt, use_container_width=True, hide_index=True)

        gmaps_url = build_google_maps_url(opt_locs)
        if gmaps_url:
            st.link_button("📍 Open in Google Maps", gmaps_url)
            st.caption("This opens the full route in Google Maps with live traffic & ETA.")
        else:
            st.error("Could not build Google Maps URL.")
    else:
        st.info("Optimize the route to see the ordered list and Google Maps link.")

    # --- Details button (optional) ---
    st.markdown("### Detailed directions")

    if st.session_state["route_result"] and st.session_state["locations"]:
        if st.button("🔍 Show detailed turn-by-turn instructions"):
            display_clean_route_info(
                st.session_state["route_result"],
                st.session_state["locations"],
            )
    else:
        st.caption("Details will be available after you optimize a route.")