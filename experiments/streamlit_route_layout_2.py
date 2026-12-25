import os
import json
import requests
import urllib.parse

import streamlit as st
import pandas as pd


# ---------- Config & Helpers ----------

st.set_page_config(page_title="Route Optimizer", page_icon="🗺️", layout="wide")

st.title("🗺️ Route Optimizer → Google Maps Link")

st.markdown(
    """
This app:
1. Takes a list of **locations (lat,lng)**  
2. Sends them to **Ola Maps Route Optimizer**  
3. Lets you optionally view **detailed route steps**  
4. Builds an **optimized order** of your locations  
5. Gives you a **Google Maps link** for navigation  
"""
)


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
    st.warning(
        "No Ola Maps API key found. Please set `OLA_MAP_API_KEY` in environment or Streamlit secrets."
    )


def optimize_route(locations, api_key, round_trip=False):
    """
    Call Ola Maps Route Optimizer API.

    locations: list of (lat, lng)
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
    Prints a human-readable summary of the optimized route.
    Uses the Ola Maps raw response and the original location list.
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


def parse_locations(text: str):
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


# ---------- Session State ----------

if "route_result" not in st.session_state:
    st.session_state["route_result"] = None
if "original_locations" not in st.session_state:
    st.session_state["original_locations"] = None
if "optimized_locations" not in st.session_state:
    st.session_state["optimized_locations"] = None
if "locations_list" not in st.session_state:
    # default example list
    st.session_state["locations_list"] = [
        (19.0760, 72.8777),
        (19.2183, 72.9781),
        (19.0518, 72.8341),
        (19.1676, 72.8562),
    ]


# ---------- STEP 1: ENTER LOCATIONS (IMPROVED UI) ----------

st.markdown("### 1️⃣ Enter Locations")

# Two columns: left = input methods, right = preview of current locations
col_left, col_right = st.columns([1.4, 1])

with col_left:
    st.markdown("Choose how you want to enter locations:")

    tabs = st.tabs(["➕ Quick Add", "📝 Bulk Paste", "📊 Table Editor"])

    # --- Quick Add ---
    with tabs[0]:
        st.markdown("Add a single coordinate at a time.")

        q1, q2, q3 = st.columns([1, 1, 0.6])
        with q1:
            quick_lat = st.number_input(
                "Latitude", value=19.0760, key="quick_lat"
            )
        with q2:
            quick_lng = st.number_input(
                "Longitude", value=72.8777, key="quick_lng"
            )
        with q3:
            st.write("")  # spacing
            if st.button("Add", key="quick_add_btn"):
                st.session_state["locations_list"].append(
                    (quick_lat, quick_lng)
                )
                st.success("Location added.")

    # --- Bulk Paste ---
    with tabs[1]:
        st.markdown(
            """
Paste one `lat,lng` per line.  
Example: `19.0760,72.8777`
"""
        )

        # show current list as default
        default_text = "\n".join(
            f"{lat},{lng}" for lat, lng in st.session_state["locations_list"]
        )

        locations_text = st.text_area(
            "Locations (first is Start, last is End)",
            value=default_text,
            height=150,
            key="bulk_text_area",
        )

        b1, b2 = st.columns(2)
        with b1:
            if st.button("Replace list with this text"):
                try:
                    locs = parse_locations(locations_text)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state["locations_list"] = locs
                    st.success("Locations list replaced.")
        with b2:
            if st.button("Append to existing list"):
                try:
                    locs = parse_locations(locations_text)
                except ValueError as e:
                    st.error(str(e))
                else:
                    st.session_state["locations_list"].extend(locs)
                    st.success("Locations appended.")

    # --- Table Editor ---
    with tabs[2]:
        st.markdown("Edit locations in a table (you can add/remove rows).")

        df = pd.DataFrame(
            st.session_state["locations_list"], columns=["lat", "lng"]
        )

        edited = st.data_editor(
            df,
            num_rows="dynamic",
            use_container_width=True,
            key="table_editor",
        )

        if st.button("Save table"):
            try:
                new_locs = [
                    (float(row["lat"]), float(row["lng"]))
                    for _, row in edited.iterrows()
                ]
                if len(new_locs) < 2:
                    st.error(
                        "Please keep at least 2 locations (start and end)."
                    )
                else:
                    st.session_state["locations_list"] = new_locs
                    st.success("Locations updated from table.")
            except Exception as e:
                st.error(f"Error saving table: {e}")

with col_right:
    st.markdown("#### Current Locations")

    if st.session_state["locations_list"]:
        df_current = pd.DataFrame(
            [
                {"#": i, "lat": lat, "lng": lng}
                for i, (lat, lng) in enumerate(st.session_state["locations_list"])
            ]
        )

        st.dataframe(df_current, hide_index=True, use_container_width=True)
    else:
        st.info("No locations added yet.")

    # Clear all button
    if st.button("Clear all locations"):
        st.session_state["locations_list"] = []
        st.session_state["route_result"] = None
        st.session_state["optimized_locations"] = None
        st.info("All locations cleared.")


# ---------- STEP 2: OPTIMIZE ROUTE ----------

st.markdown("### 2️⃣ Optimize Route via Ola Maps")

c1, c2 = st.columns([1, 1])
with c1:
    round_trip = st.checkbox(
        "Round trip (end where you start)", value=False, key="round_trip"
    )
with c2:
    st.write("")  # spacing
    optimize_clicked = st.button("Optimize Route")

if optimize_clicked:
    if not API_KEY:
        st.error("Missing Ola Maps API key. Cannot call the API.")
    elif len(st.session_state["locations_list"]) < 2:
        st.error("Please enter at least 2 locations (start and end).")
    else:
        st.info("Calling Ola Maps Route Optimizer...")
        result = optimize_route(
            st.session_state["locations_list"], API_KEY, round_trip
        )

        if "error" in result:
            st.error(result["error"])
        else:
            st.success("Route optimization successful ✅")
            st.session_state["route_result"] = result
            st.session_state["original_locations"] = st.session_state[
                "locations_list"
            ]

            # Build optimized_locations immediately (for Google Maps link)
            route = result["routes"][0]
            order = route.get("waypoint_order", [])
            if order:
                optimized_locations = [
                    st.session_state["locations_list"][i] for i in order
                ]
            else:
                # fallback: keep same order
                optimized_locations = st.session_state["locations_list"]

            st.session_state["optimized_locations"] = optimized_locations

            st.write("**Optimized visit order (coordinates):**")
            for idx, (lat, lng) in enumerate(
                optimized_locations, start=1
            ):
                st.write(f"{idx}. ({lat}, {lng})")


# ---------- STEP 3: OPTIONAL DETAILS ----------

st.markdown("### 3️⃣ Optional: View Route Details")

if (
    st.session_state["route_result"]
    and st.session_state["original_locations"]
):
    if st.button("Details"):
        display_clean_route_info(
            st.session_state["route_result"],
            st.session_state["original_locations"],
        )
else:
    st.caption("Details will be available after you optimize a route.")


# ---------- STEP 4: GOOGLE MAPS LINK ----------

st.markdown("### 4️⃣ Open Optimized Route in Google Maps")

if st.session_state["optimized_locations"]:
    gmaps_url = build_google_maps_url(
        st.session_state["optimized_locations"]
    )
    if gmaps_url:
        # Button that opens link
        st.link_button("🚀 Optimized Route", gmaps_url)
        st.caption(
            "Click the button above to open the optimized route in Google Maps."
        )
    else:
        st.error("Could not build Google Maps URL.")
else:
    st.caption("Google Maps link will be available after route optimization.")
