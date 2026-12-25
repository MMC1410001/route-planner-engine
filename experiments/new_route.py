import os
import requests
from urllib.parse import quote

from static_map_generator import generate_static_map_url, save_static_map_image
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OLA_MAP_API_KEY")


def optimize_route(locations):
    """
    locations: list of (lat, lng)
    """

    locations_str = "|".join(f"{lat},{lng}" for lat, lng in locations)

    url = "https://api.olamaps.io/routing/v1/routeOptimizer"

    params = {
        "locations": locations_str,
        "source": "first",
        "destination": "last",
        "round_trip": "false",
        "mode": "driving",
        "steps": "true",
        "overview": "full",
        "language": "en",
        "api_key": API_KEY
    }

    response = requests.post(url, params=params)

    print("STATUS:", response.status_code)
    #print("RAW RESPONSE:", response.text)

    if response.status_code != 200:
        return {"error": response.text}

    return response.json()


def print_optimized_route(result, locations):
    if "routes" not in result:
        print("No route returned")
        return

    route = result["routes"][0]

    order = route.get("waypoint_order", [])
    print("\nOptimized Visit Order (Indexes):", order)

    print("\nOptimized Coordinates:")
    for i in order:
        print(f"{i+1}. {locations[i]}")

    leg = route["legs"][0]
    print("\nTotal Distance (km):", leg["distance"] / 1000)
    print("Total Duration (min):", leg["duration"] / 60)


def format_ola_route_response(data):
    """
    Makes Ola Maps Route Optimizer response human-readable
    """

    formatted = {}

    # Waypoint order (optimized order)
    formatted["optimized_waypoint_order"] = data.get("waypoint_order", [])

    routes = data.get("routes", [])
    formatted_routes = []

    for route_index, route in enumerate(routes):
        route_info = {
            "route_number": route_index + 1,
            "total_distance_meters": route.get("distance"),
            "total_distance_km": route.get("readable_distance"),
            "total_duration_seconds": route.get("duration"),
            "total_duration": route.get("readable_duration"),
            "legs": []
        }

        for leg_index, leg in enumerate(route.get("legs", [])):
            leg_info = {
                "leg_number": leg_index + 1,
                "start_address": leg.get("start_address"),
                "end_address": leg.get("end_address"),
                "distance_meters": leg.get("distance"),
                "distance_km": leg.get("readable_distance"),
                "duration": leg.get("readable_duration"),
                "steps": []
            }

            for step in leg.get("steps", []):
                step_info = {
                    "instruction": step.get("instructions"),
                    "distance": step.get("readable_distance"),
                    "duration": step.get("readable_duration"),
                    "maneuver": step.get("maneuver")
                }
                leg_info["steps"].append(step_info)

            route_info["legs"].append(leg_info)

        formatted_routes.append(route_info)

    formatted["routes"] = formatted_routes
    return formatted


def display_clean_route_info(raw_response, original_locations):
    """
    Converts Ola Maps raw response into clean readable output
    """

    if "routes" not in raw_response or not raw_response["routes"]:
        print("❌ No routes found")
        return

    route = raw_response["routes"][0]
    legs = route.get("legs", [])

    print("\n✅ OPTIMIZED ROUTE SUMMARY")
    print("-" * 40)

    # Optimized order
    order = route.get("waypoint_order", [])
    if order:
        print("\n📍 Optimized Visit Order:")
        for idx, i in enumerate(order, start=1):
            lat, lng = original_locations[i]
            print(f"  {idx}. {lat}, {lng}")

    # Total distance & duration
    total_distance = sum(leg["distance"] for leg in legs)
    total_duration = sum(leg["duration"] for leg in legs)

    print("\n📏 Total Distance:", round(total_distance / 1000, 2), "km")
    print("⏱️ Total Duration:", round(total_duration / 60, 1), "mins")

    # Legs & steps
    for leg_index, leg in enumerate(legs, start=1):
        print(f"\n🚗 LEG {leg_index}")
        print(f"From: {leg.get('start_address')}")
        print(f"To  : {leg.get('end_address')}")
        print("Distance:", leg["readable_distance"])
        print("Duration:", leg["readable_duration"])

        # print("\n🧭 Turn-by-turn:")
        # for step_index, step in enumerate(leg.get("steps", []), start=1):
        #     print(
        #         f"  {step_index}. {step['instructions']} "
        #         f"({step['readable_distance']}, {step['readable_duration']})"
        #     )

    print("\n✅ END OF ROUTE\n")


def build_google_maps_directions_url(ordered_locations):
    """
    Build a Google Maps Directions URL from ordered (lat, lng) points.

    - origin: first point
    - destination: last point
    - waypoints: all intermediate points (if any)

    When user clicks this URL (mobile / desktop), Google Maps opens
    with the full route and live traffic / ETA.
    """
    if not ordered_locations or len(ordered_locations) < 2:
        return None

    base = "https://www.google.com/maps/dir/?api=1"

    origin_lat, origin_lng = ordered_locations[0]
    dest_lat, dest_lng = ordered_locations[-1]

    origin = f"{origin_lat},{origin_lng}"
    destination = f"{dest_lat},{dest_lng}"

    url = f"{base}&origin={quote(origin)}&destination={quote(destination)}"

    # Intermediate points as waypoints
    if len(ordered_locations) > 2:
        waypoint_strs = [
            f"{lat},{lng}" for (lat, lng) in ordered_locations[1:-1]
        ]
        waypoints_param = "|".join(waypoint_strs)
        url += "&waypoints=" + quote(waypoints_param)

    return url


# ✅ Example usage
if __name__ == "__main__":
    locations = [
        (19.0760, 72.8777),   # Start
        (19.2183, 72.9781),
        (19.0518, 72.8341),
        (19.1676, 72.8562),
    ]

    # 1) Get optimized route from Ola
    result = optimize_route(locations)

    # 2) Pretty console summary
    display_clean_route_info(result, locations)

    # 3) Get optimized order from Ola response
    if "routes" not in result or not result["routes"]:
        raise SystemExit("No routes returned from Ola Maps")

    route = result["routes"][0]
    order = route.get("waypoint_order", [])

    if not order:
        raise SystemExit("No waypoint_order in Ola response")

    # 4) Build ordered locations as per optimized sequence
    ordered_locations = [locations[i] for i in order]

    # 5) Generate Ola static map (image)
    map_url = generate_static_map_url(ordered_locations)
    print("\nStatic Map URL:\n", map_url)
    save_static_map_image(map_url)

    # 6) Generate Google Maps Directions URL
    gmaps_url = build_google_maps_directions_url(ordered_locations)
    if gmaps_url:
        print("\nGoogle Maps Directions URL:")
        print(gmaps_url)
    else:
        print("\nCould not build Google Maps URL (need at least 2 points).")
