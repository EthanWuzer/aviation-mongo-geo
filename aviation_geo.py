"""
Aviation Facilities Geospatial Queries
=======================================
Downloads the FAA Aviation Facilities CSV, loads it into MongoDB with a
2dsphere index, then runs 4 geospatial queries.

Requirements: pymongo, requests
MongoDB must be running at mongodb://localhost:27017
"""

import csv
import io
import sys

import requests
from pymongo import MongoClient, GEOSPHERE

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
CSV_URL = (
    "https://ngda-transportation-geoplatform.hub.arcgis.com/api/download/v1/"
    "items/1551114f78e34d8395fd77bf41cd8a80/csv?layers=0"
)
MONGO_URI = "mongodb://localhost:27017"
DB_NAME = "aviation_db"
COLLECTION_NAME = "facilities"
BATCH_SIZE = 500

FACILITY_TYPE_LABELS = {
    "A": "Airport",
    "B": "Balloonport",
    "C": "Seaplane Base",
    "G": "Gliderport",
    "H": "Heliport",
    "S": "Stolport",
    "U": "Ultralight",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def header(title: str) -> None:
    print()
    print("=" * 70)
    print(f"  {title}")
    print("=" * 70)


def type_label(code: str) -> str:
    return FACILITY_TYPE_LABELS.get(code, code or "Unknown")


# ---------------------------------------------------------------------------
# Step 1: Download & load
# ---------------------------------------------------------------------------
def download_and_load(collection) -> None:
    header("Step 1 — Downloading & Loading Data")
    print(f"Fetching: {CSV_URL}")

    response = requests.get(CSV_URL, stream=True, timeout=120)
    response.raise_for_status()

    # Decode entire response into a string (dataset is ~5–10 MB)
    content = response.content.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(content))

    print("Dropping existing collection …")
    collection.drop()

    batch = []
    inserted = skipped = 0

    for row in reader:
        try:
            lat = float(row["LAT_DECIMAL"])
            lon = float(row["LONG_DECIMAL"])
        except (ValueError, KeyError):
            skipped += 1
            continue

        # Sanity-check valid WGS84 range
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            skipped += 1
            continue

        doc = {
            "ARPT_NAME":      row.get("ARPT_NAME", "").strip(),
            "CITY":           row.get("CITY", "").strip(),
            "STATE_NAME":     row.get("STATE_NAME", "").strip(),
            "STATE_CODE":     row.get("STATE_CODE", "").strip(),
            "SITE_TYPE_CODE": row.get("SITE_TYPE_CODE", "").strip(),
            "ARPT_ID":        row.get("ARPT_ID", "").strip(),
            "ELEV":           row.get("ELEV", "").strip(),
            "location": {
                "type": "Point",
                "coordinates": [lon, lat],   # GeoJSON: [longitude, latitude]
            },
        }
        batch.append(doc)

        if len(batch) >= BATCH_SIZE:
            collection.insert_many(batch)
            inserted += len(batch)
            batch.clear()
            print(f"  … inserted {inserted} so far", end="\r")

    if batch:
        collection.insert_many(batch)
        inserted += len(batch)

    print(f"\nInserted {inserted} documents, skipped {skipped} rows.")

    print("Creating 2dsphere index on 'location' …")
    collection.create_index([("location", GEOSPHERE)])
    print("Index created.")


# ---------------------------------------------------------------------------
# Query 1: $nearSphere + $maxDistance — airports within 200 km of Nashville
# ---------------------------------------------------------------------------
def query_near_nashville(collection) -> None:
    header("Query 1 — $nearSphere + $maxDistance: Facilities within 200 km of Nashville, TN")

    NASHVILLE = {"type": "Point", "coordinates": [-86.7816, 36.1627]}
    MAX_DIST_M = 200_000  # 200 km in metres

    results = list(collection.find(
        {
            "location": {
                "$nearSphere": {
                    "$geometry": NASHVILLE,
                    "$maxDistance": MAX_DIST_M,
                }
            }
        },
        {"_id": 0, "ARPT_NAME": 1, "CITY": 1, "STATE_NAME": 1, "SITE_TYPE_CODE": 1},
    ))

    print(f"Found {len(results)} facilities within 200 km of Nashville, TN\n")
    print(f"{'Name':<40} {'City':<20} {'State':<15} {'Type'}")
    print("-" * 90)
    for r in results:
        print(
            f"{r.get('ARPT_NAME',''):<40} "
            f"{r.get('CITY',''):<20} "
            f"{r.get('STATE_NAME',''):<15} "
            f"{type_label(r.get('SITE_TYPE_CODE',''))}"
        )


# ---------------------------------------------------------------------------
# Query 2: $geoWithin + $geometry (Polygon) — Southeast US
# ---------------------------------------------------------------------------
def query_southeast_polygon(collection) -> None:
    header("Query 2 — $geoWithin + $geometry (Polygon): Facilities in Southeast US")

    # Counterclockwise polygon bounding FL, GA, AL, MS, TN, SC, NC
    # approx: lon -92→-75, lat 24→37
    SE_POLYGON = {
        "type": "Polygon",
        "coordinates": [[
            [-92.0, 24.0],
            [-75.0, 24.0],
            [-75.0, 37.0],
            [-92.0, 37.0],
            [-92.0, 24.0],   # closing vertex
        ]],
    }

    results = list(collection.find(
        {
            "location": {
                "$geoWithin": {
                    "$geometry": SE_POLYGON,
                }
            }
        },
        {"_id": 0, "ARPT_NAME": 1, "CITY": 1, "STATE_NAME": 1, "SITE_TYPE_CODE": 1},
    ))

    print(f"Found {len(results)} facilities inside Southeast US polygon\n")
    print(f"Showing first 15 results:\n")
    print(f"{'Name':<40} {'City':<20} {'State':<15} {'Type'}")
    print("-" * 90)
    for r in results[:15]:
        print(
            f"{r.get('ARPT_NAME',''):<40} "
            f"{r.get('CITY',''):<20} "
            f"{r.get('STATE_NAME',''):<15} "
            f"{type_label(r.get('SITE_TYPE_CODE',''))}"
        )


# ---------------------------------------------------------------------------
# Query 3: $geoNear aggregation — 5 nearest facilities to Memphis, TN
# ---------------------------------------------------------------------------
def query_nearest_memphis(collection) -> None:
    header("Query 3 — $geoNear: 5 Nearest Facilities to Memphis, TN")

    MEMPHIS = {"type": "Point", "coordinates": [-90.0490, 35.1495]}

    pipeline = [
        {
            "$geoNear": {
                "near": MEMPHIS,
                "distanceField": "dist_meters",
                "spherical": True,
            }
        },
        {"$limit": 5},
        {
            "$project": {
                "_id": 0,
                "ARPT_NAME": 1,
                "CITY": 1,
                "STATE_NAME": 1,
                "SITE_TYPE_CODE": 1,
                "dist_meters": 1,
            }
        },
    ]

    results = list(collection.aggregate(pipeline))

    print(f"{'Rank':<5} {'Name':<40} {'City':<20} {'State':<12} {'Type':<15} {'Distance'}")
    print("-" * 105)
    for i, r in enumerate(results, 1):
        dist_km = r.get("dist_meters", 0) / 1000
        print(
            f"{i:<5} "
            f"{r.get('ARPT_NAME',''):<40} "
            f"{r.get('CITY',''):<20} "
            f"{r.get('STATE_NAME',''):<12} "
            f"{type_label(r.get('SITE_TYPE_CODE','')):<15} "
            f"{dist_km:.2f} km"
        )


# ---------------------------------------------------------------------------
# Query 4: $centerSphere aggregation — group by facility type within 500 km
#          of the geographic center of the US
# ---------------------------------------------------------------------------
def query_center_us_by_type(collection) -> None:
    header(
        "Query 4 — $centerSphere + $group: Facility Types within 500 km of "
        "US Geographic Center (39.5°N, 98.35°W)"
    )

    EARTH_RADIUS_KM = 6371.0
    radius_radians = 500.0 / EARTH_RADIUS_KM   # ~0.07849

    pipeline = [
        {
            "$match": {
                "location": {
                    "$geoWithin": {
                        "$centerSphere": [[-98.35, 39.5], radius_radians],
                    }
                }
            }
        },
        {
            "$group": {
                "_id": "$SITE_TYPE_CODE",
                "count": {"$sum": 1},
            }
        },
        {"$sort": {"count": -1}},
    ]

    results = list(collection.aggregate(pipeline))

    total = sum(r["count"] for r in results)
    print(f"Total facilities within 500 km of US center: {total}\n")
    print(f"{'Facility Type Code':<22} {'Label':<20} {'Count':>8}")
    print("-" * 55)
    for r in results:
        code = r["_id"] or "?"
        print(f"{code:<22} {type_label(code):<20} {r['count']:>8}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    print("Aviation Facilities Geospatial Queries")
    print("Connecting to MongoDB at", MONGO_URI)

    client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    try:
        client.admin.command("ping")
    except Exception as exc:
        print(f"ERROR: Cannot connect to MongoDB — {exc}", file=sys.stderr)
        sys.exit(1)

    db = client[DB_NAME]
    collection = db[COLLECTION_NAME]

    download_and_load(collection)
    query_near_nashville(collection)
    query_southeast_polygon(collection)
    query_nearest_memphis(collection)
    query_center_us_by_type(collection)

    print()
    print("Done.")


if __name__ == "__main__":
    main()
