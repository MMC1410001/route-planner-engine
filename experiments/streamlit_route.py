import os
import json
import requests
import urllib.parse

import streamlit as st


# ---------- Config & Helpers ----------

def get_api_key():
    """
    Tries to read Ola Maps API key from Streamlit secrets,
    then from environment variable.
    """
    key = None
    # 1. Try Streamlit secrets (recommended in deployment)
    try:
        key = st.secrets.get("OLA_MAP_API_KEY", None)
    except Exception:
        key = None

    # 2. Fallback: environment variable
    if not key:
        key = os.getenv("OLA_MAP_API_KEY")

    return key


def optimize_route(locations, api_key, round_trip):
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


# ---------- Streamlit UI ----------

st.set_page_config(page_title="Route Optimizer", page_icon="🗺️")

st.title("🗺️ Route Optimizer")

st.markdown(
    """
Get your route optimized here.
"""
)

api_key = get_api_key()
if not api_key:
    st.warning("No Ola Maps API key found. Please set `OLA_MAP_API_KEY` in environment or Streamlit secrets.")

st.markdown("### 1️⃣ Enter Locations")

st.markdown(
    """
Enter one coordinate per line in the format:  
`lat,lng`  
Example:  
`19.0760,72.8777`
"""
)

locations_text = st.text_area(
    "Locations (first is Start, last is End)", 
    value="19.0760,72.8777\n19.2183,72.9781\n19.0518,72.8341\n19.1676,72.8562",
    height=150,
)

if "route_result" not in st.session_state:
    st.session_state["route_result"] = None
if "original_locations" not in st.session_state:
    st.session_state["original_locations"] = None
if "optimized_locations" not in st.session_state:
    st.session_state["optimized_locations"] = None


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

# Round-trip option
round_trip = st.checkbox("Make this a Round Trip (return to start)", value=False)

st.markdown("### 2️⃣ Optimize Route")

if st.button("Optimize Route"):
    if not api_key:
        st.error("Missing Ola Maps API key. Cannot call the API.")
    else:
        try:
            locations = parse_locations(locations_text)
        except ValueError as e:
            st.error(str(e))
        else:
            st.info("Calling Route Optimizer...")
            result = optimize_route(locations, api_key, round_trip)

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

                st.write("**Optimized visit order (coordinates):**")
                for idx, (lat, lng) in enumerate(optimized_locations, start=1):
                    st.write(f"{idx}. ({lat}, {lng})")


st.markdown("### 3️⃣ View Route Details")

if st.session_state["route_result"] and st.session_state["original_locations"]:
    if st.button("Detailed Route"):
        display_clean_route_info(
            st.session_state["route_result"], 
            st.session_state["original_locations"]
        )
else:
    st.caption("Details will be available after you optimize a route.")


st.markdown("### 4️⃣ Open Optimized Route Here")

if st.session_state["optimized_locations"]:
    gmaps_url = build_google_maps_url(st.session_state["optimized_locations"])
    if gmaps_url:
        # Button that opens link
        st.link_button("🚀 Optimized Route", gmaps_url)
        st.caption("Click the button above to open the optimized route in Google Maps.")
    else:
        st.error("Could not build Google Maps URL.")
else:
    st.caption("Google Maps link will be available after route optimization.")
