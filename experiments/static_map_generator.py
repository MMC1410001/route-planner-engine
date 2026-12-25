import os
import urllib.parse
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("OLA_MAP_API_KEY")

STATIC_MAP_BASE_URL = (
    "https://api.olamaps.io/tiles/v1/styles/"
    "default-light-standard/static/auto/800x600.png"
)


def generate_static_map_url(ordered_locations):
    """
    ordered_locations: list of (lat, lng) in optimized order
    """

    # ⚠️ Ola expects lng,lat
    path_points = "|".join(
        f"{lng},{lat}" for lat, lng in ordered_locations
    )

    path = f"{path_points}|width:6|stroke:#0066ff"

    # Start & End markers
    markers = (
        f"{ordered_locations[0][1]},{ordered_locations[0][0]}|"
        f"{ordered_locations[-1][1]},{ordered_locations[-1][0]}|color:red"
    )

    params = {
        "path": path,
        "markers": markers,
        "api_key": API_KEY
    }

    return STATIC_MAP_BASE_URL + "?" + urllib.parse.urlencode(
        params, safe="|,:#"
    )


def save_static_map_image(url, filename="optimized_route.png"):
    headers = {
        "X-API-Key": API_KEY
    }

    response = requests.get(url, headers=headers)

    print("STATUS:", response.status_code)
    #print("RAW RESPONSE:", response.text[:200])

    response.raise_for_status()

    with open(filename, "wb") as f:
        f.write(response.content)

    print(f"✅ Static map saved as {filename}")

