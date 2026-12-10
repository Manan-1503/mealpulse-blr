import math
import time
import requests
import pandas as pd


# ============================================================
# PART 1: Fetch Real Hourly Bengaluru Weather (Open-Meteo API)
# ============================================================
def fetch_bengaluru_weather(start_date="2026-06-01", end_date="2026-09-30"):
    print(f"[1/2] Calling Open-Meteo REST API ({start_date} to {end_date})...")

    url = "https://archive-api.open-meteo.com/v1/archive"
    params = {
        "latitude": 12.9716,           # Bengaluru city center
        "longitude": 77.5946,
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "temperature_2m,rain,weather_code",
        "timezone": "Asia/Kolkata"
    }

    # Send HTTP GET request with query parameters
    response = requests.get(url, params=params, timeout=30)
    response.raise_for_status()        # Stop loudly if API returns an HTTP error

    # Parse JSON text into a standard Python dictionary
    data = response.json()
    hourly = data["hourly"]

    df = pd.DataFrame({
        "weather_hour": pd.to_datetime(hourly["time"]).strftime("%Y-%m-%d %H:00:00"),
        "temperature_c": hourly["temperature_2m"],
        "rain_mm": hourly["rain"],
        "weather_code": hourly["weather_code"]
    })

    # Clean nulls and bucket hourly rainfall into operational tiers
    df["rain_mm"] = df["rain_mm"].fillna(0.0)
    df["rain_category"] = pd.cut(
        df["rain_mm"],
        bins=[-0.1, 0.2, 2.5, 1000],
        labels=["Dry", "Light Rain", "Heavy Rain"]
    )

    output_path = "data/raw/bengaluru_weather_2026.csv"
    df.to_csv(output_path, index=False)

    rainy_hours = int((df["rain_mm"] > 0.2).sum())
    heavy_hours = int((df["rain_mm"] > 2.5).sum())
    print(f"  -> Saved {len(df):,} hourly records to {output_path}")
    print(f"  -> Real 2026 Bengaluru monsoon stats: {rainy_hours} rainy hours ({heavy_hours} heavy rain hours)\n")
    return df


# ============================================================
# PART 2: Fetch Real Road Distances (OSRM Routing API)
# ============================================================
def haversine_fallback(lat1, lon1, lat2, lon2):
    """Backup road estimate if the free OSRM server is temporarily busy."""
    R = 6371.0
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    )
    straight_km = R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    road_km = round(straight_km * 1.35, 2)
    travel_mins = round((road_km / 18.0) * 60, 1)  # Avg 18 km/h Bengaluru traffic
    return road_km, travel_mins


def fetch_bengaluru_routes():
    print("[2/2] Calling OSRM Routing REST API for 4 Bengaluru kitchens -> 12 zones...")

    kitchens = [
        {"kitchen_id": "K1", "kitchen_name": "MealPulse Indiranagar", "area": "Indiranagar",
         "latitude": 12.9784, "longitude": 77.6408, "monthly_fixed_cost_inr": 260000, "max_hourly_capacity": 42},
        {"kitchen_id": "K2", "kitchen_name": "MealPulse Koramangala", "area": "Koramangala",
         "latitude": 12.9352, "longitude": 77.6245, "monthly_fixed_cost_inr": 285000, "max_hourly_capacity": 45},
        {"kitchen_id": "K3", "kitchen_name": "MealPulse HSR Layout", "area": "HSR Layout",
         "latitude": 12.9121, "longitude": 77.6446, "monthly_fixed_cost_inr": 240000, "max_hourly_capacity": 38},
        {"kitchen_id": "K4", "kitchen_name": "MealPulse Whitefield", "area": "Whitefield",
         "latitude": 12.9698, "longitude": 77.7500, "monthly_fixed_cost_inr": 230000, "max_hourly_capacity": 35},
    ]

    zones_by_kitchen = {
        "K1": [("Domlur", 12.9609, 77.6387), ("Ulsoor", 12.9817, 77.6285), ("CV Raman Nagar", 12.9855, 77.6639)],
        "K2": [("BTM Layout", 12.9166, 77.6101), ("Ejipura", 12.9422, 77.6295), ("Adugodi", 12.9410, 77.6068)],
        "K3": [("Bellandur", 12.9259, 77.6762), ("Haralur", 12.9038, 77.6578), ("Bommanahalli", 12.9009, 77.6242)],
        "K4": [("Marathahalli", 12.9591, 77.6974), ("Brookefield", 12.9655, 77.7185), ("Kadugodi", 12.9968, 77.7610)],
    }

    routes = []
    route_num = 1

    for k in kitchens:
        for zone_name, zlat, zlon in zones_by_kitchen[k["kitchen_id"]]:
            route_id = f"R{route_num:02d}"
            # OSRM expects longitude FIRST, then latitude
            osrm_url = (
                f"https://router.project-osrm.org/route/v1/driving/"
                f"{k['longitude']},{k['latitude']};{zlon},{zlat}?overview=false"
            )

            try:
                resp = requests.get(osrm_url, timeout=15)
                resp.raise_for_status()
                payload = resp.json()

                if payload.get("code") == "Ok":
                    route_info = payload["routes"][0]
                    dist_km = round(route_info["distance"] / 1000.0, 2)  # meters -> km
                    # Multiply OSRM free-flow time by 1.6 for realistic Bengaluru traffic
                    travel_mins = round((route_info["duration"] / 60.0) * 1.6, 1)
                    source = "OSRM_API"
                else:
                    dist_km, travel_mins = haversine_fallback(k["latitude"], k["longitude"], zlat, zlon)
                    source = "FALLBACK"
            except Exception:
                dist_km, travel_mins = haversine_fallback(k["latitude"], k["longitude"], zlat, zlon)
                source = "FALLBACK"

            routes.append({
                "route_id": route_id,
                "kitchen_id": k["kitchen_id"],
                "zone_name": zone_name,
                "zone_lat": zlat,
                "zone_lon": zlon,
                "road_distance_km": dist_km,
                "base_travel_mins": travel_mins,
                "data_source": source
            })
            print(f"  -> {k['area']} -> {zone_name}: {dist_km} km | {travel_mins} mins [{source}]")
            route_num += 1
            time.sleep(1.1)  # Respect OSRM's 1-request-per-second fair-use limit

    pd.DataFrame(kitchens).to_csv("data/raw/kitchens.csv", index=False)
    routes_df = pd.DataFrame(routes)
    routes_df.to_csv("data/raw/bengaluru_routes.csv", index=False)
    print("\n  -> Saved kitchens.csv and bengaluru_routes.csv to data/raw/")
    return routes_df


if __name__ == "__main__":
    fetch_bengaluru_weather()
    fetch_bengaluru_routes()
    print("\nPhase 1 API ingestion complete!")