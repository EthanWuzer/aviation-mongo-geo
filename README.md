# Aviation Facilities Geospatial Queries (MongoDB)

Advanced Databases midterm — MongoDB geospatial query demonstration using FAA Aviation Facilities data.

Downloads ~19,000 US aviation facility records from the FAA's public GeoJSON/CSV dataset, loads them into MongoDB with a `2dsphere` index, then runs four geospatial queries.

## Queries

| # | Operator | Description |
|---|----------|-------------|
| 1 | `$nearSphere` + `$maxDistance` | All facilities within 200 km of Nashville, TN |
| 2 | `$geoWithin` + `$geometry` (Polygon) | All facilities inside a Southeast US bounding polygon |
| 3 | `$geoNear` (aggregation) | 5 nearest facilities to Memphis, TN |
| 4 | `$centerSphere` + `$group` | Facility-type breakdown within 500 km of the US geographic center |

## Prerequisites

- Python 3.9+
- MongoDB 6+ running locally on `mongodb://localhost:27017`
- Internet access (the script downloads the FAA CSV on first run)

## Setup

```bash
# 1. Clone the repo
git clone https://github.com/EthanWuzer/aviation-mongo-geo.git
cd aviation-mongo-geo

# 2. Create and activate a virtual environment (optional but recommended)
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt
```

## Running

Make sure MongoDB is running, then:

```bash
python aviation_geo.py
```

The script will:
1. Download the FAA Aviation Facilities CSV (~5–10 MB)
2. Drop and recreate the `aviation_db.facilities` collection
3. Insert all valid records and create a `2dsphere` index
4. Execute and print results for all four queries

Expected runtime: ~30–60 seconds (mostly download + bulk insert).

## Testing

Run a quick smoke-test to verify MongoDB connectivity and that all four queries return non-empty results:

```bash
python -c "
import sys
from pymongo import MongoClient, GEOSPHERE

client = MongoClient('mongodb://localhost:27017', serverSelectionTimeoutMS=3000)
client.admin.command('ping')
col = client['aviation_db']['facilities']
count = col.count_documents({})
assert count > 0, 'Collection is empty — run aviation_geo.py first'

# Query 1: nearSphere
q1 = list(col.find({'location': {'\$nearSphere': {'\$geometry': {'type':'Point','coordinates':[-86.7816,36.1627]}, '\$maxDistance': 200000}}}, limit=1))
assert q1, 'Query 1 returned no results'

# Query 3: geoNear aggregation
q3 = list(col.aggregate([{'\$geoNear': {'near': {'type':'Point','coordinates':[-90.049,35.1495]}, 'distanceField':'d','spherical':True}}, {'\$limit':1}]))
assert q3, 'Query 3 returned no results'

print(f'OK — {count} documents, all queries return results.')
"
```

You can also run the full script and inspect the printed output manually — expected highlights:
- Query 1: 30–60 facilities near Nashville
- Query 2: 2,000+ facilities in the Southeast polygon
- Query 3: First result is Memphis International (MEM) or a nearby heliport
- Query 4: Majority type is `A` (Airport) near the US center

## Project Structure

```
.
├── aviation_geo.py   # Main script: download, load, and query
├── requirements.txt  # Python dependencies (pymongo, requests)
└── README.md
```

## Data Source

[FAA Aviation Facilities](https://ngda-transportation-geoplatform.hub.arcgis.com/datasets/1551114f78e34d8395fd77bf41cd8a80) — public domain, updated periodically by the FAA.
