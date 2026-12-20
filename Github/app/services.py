
import requests
import pandas as pd
from datetime import date

from . import db
from .models import Dataset, Observation


NASA_URL = "https://power.larc.nasa.gov/api/temporal/monthly/point"

PARAMETERS = "T2M,T2M_MAX,T2M_MIN,RH2M,PRECTOTCORR,WS2M"

LOCATIONS = [
    ("Delhi", 28.7041, 77.1025),
    ("Mumbai", 19.0760, 72.8777),
    ("Bengaluru", 12.9716, 77.5946),
    ("Chennai", 13.0827, 80.2707),
    ("Kolkata", 22.5726, 88.3639),
    ("Hyderabad", 17.3850, 78.4867),
    ("Ahmedabad", 23.0225, 72.5714),
    ("Pune", 18.5204, 73.8567),
    ("Jaipur", 26.9124, 75.7873),
    ("Lucknow", 26.8467, 80.9462),
    ("Bhopal", 23.2599, 77.4126),
    ("Patna", 25.5941, 85.1376),
    ("Guwahati", 26.1445, 91.7362),
    ("Thiruvananthapuram", 8.5241, 76.9366),
    ("Srinagar", 34.0837, 74.7973),
]


def fetch_power_monthly(name, lat, lon, start="2001", end=None):
    """
    Fetch monthly meteorological observations from NASA POWER.

    The Monthly API uses YYYY for start/end.
    Returned monthly records use YYYYMM keys.
    """

    end = str(end or (date.today().year - 1))
    start = str(start)

    if len(start) != 4 or len(end) != 4:
        raise ValueError("NASA POWER monthly start/end must use YYYY format.")

    if int(start) > int(end):
        raise ValueError("Start year cannot be after end year.")

    params = {
        "parameters": PARAMETERS,
        "community": "RE",
        "longitude": lon,
        "latitude": lat,
        "start": start,
        "end": end,
        "format": "JSON",
    }

    try:
        response = requests.get(
            NASA_URL,
            params=params,
            timeout=90,
        )

        if not response.ok:
            raise RuntimeError(
                f"NASA POWER returned HTTP {response.status_code}: "
                f"{response.text[:1500]}"
            )

        payload = response.json()

    except requests.RequestException as exc:
        raise RuntimeError(
            f"Network error while retrieving NASA POWER data for {name}: {exc}"
        ) from exc

    parameter_data = (
        payload.get("properties", {})
        .get("parameter", {})
    )

    if "T2M" not in parameter_data:
        raise ValueError(
            f"NASA POWER returned no T2M temperature data for {name}. "
            f"Response: {str(payload)[:1000]}"
        )

    rows = []

    for month_key in sorted(parameter_data["T2M"]):
        try:
            observation_date = pd.to_datetime(
                month_key,
                format="%Y%m",
                errors="raise",
            )
        except (ValueError, TypeError):
            continue

        row = {
            "date": observation_date.strftime("%Y-%m-%d"),
            "city": name,
            "latitude": lat,
            "longitude": lon,
        }

        for parameter in PARAMETERS.split(","):
            values = parameter_data.get(parameter, {})
            value = values.get(month_key)

            if value is None:
                row[parameter] = None
                continue

            try:
                numeric_value = float(value)
                row[parameter] = (
                    None if numeric_value == -999 else numeric_value
                )
            except (ValueError, TypeError):
                row[parameter] = None

        rows.append(row)

    df = pd.DataFrame(rows)

    if df.empty:
        raise ValueError(f"No monthly observations were returned for {name}.")

    return df


def dataframe_for(dataset_id):
    """
    Return a dataset's observations in the column format
    expected by routes.py and the analysis algorithms.
    """

    observations = (
        Observation.query
        .filter_by(dataset_id=dataset_id)
        .order_by(Observation.date.asc())
        .all()
    )

    columns = [
        "date",
        "t2m",
        "t2m_max",
        "t2m_min",
        "rh2m",
        "precipitation",
        "wind_speed",
    ]

    records = []

    for obs in observations:
        records.append({
            "date": obs.date,
            "t2m": obs.t2m,
            "t2m_max": obs.t2m_max,
            "t2m_min": obs.t2m_min,
            "rh2m": obs.rh2m,
            "precipitation": obs.precipitation,
            "wind_speed": obs.wind_speed,
        })

    return pd.DataFrame(records, columns=columns)


def preload_india_power():
    """
    Fetch NASA POWER monthly observations for the five configured
    Indian cities and save them into the existing database.

    Existing dataset records are reused. Existing observations
    are updated by month rather than duplicated.
    
    Returns the number of newly created location datasets.
    """

    end_year = str(date.today().year - 1)
    new_datasets = 0
    successful_locations = 0
    errors = []

    for name, lat, lon in LOCATIONS:

        try:
            df = fetch_power_monthly(
                name=name,
                lat=lat,
                lon=lon,
                start="2001",
                end=end_year,
            )

            dataset = Dataset.query.filter_by(
                source="NASA POWER",
                location=name,
            ).first()

            is_new = dataset is None

            if is_new:
                dataset = Dataset(
                    name=f"NASA POWER Monthly Climate - {name}",
                    description=(
                        "Monthly meteorological observations retrieved "
                        "from NASA POWER. Data are gridded meteorological "
                        "products, not direct local weather-station readings."
                    ),
                    source="NASA POWER",
                    source_url=NASA_URL,
                    location=name,
                    latitude=lat,
                    longitude=lon,
                    temporal_resolution="Monthly",
                    is_synthetic=False,
                )
                db.session.add(dataset)
                db.session.flush()

            existing = {
                obs.date: obs
                for obs in Observation.query.filter_by(
                    dataset_id=dataset.id
                ).all()
            }

            for _, row in df.iterrows():
                record_date = str(row["date"])

                values = {
                    "t2m": row.get("T2M"),
                    "t2m_max": row.get("T2M_MAX"),
                    "t2m_min": row.get("T2M_MIN"),
                    "rh2m": row.get("RH2M"),
                    "precipitation": row.get("PRECTOTCORR"),
                    "wind_speed": row.get("WS2M"),
                }

                observation = existing.get(record_date)

                if observation is None:
                    observation = Observation(
                        dataset_id=dataset.id,
                        date=record_date,
                    )
                    db.session.add(observation)

                for field, value in values.items():
                    setattr(
                        observation,
                        field,
                        None if pd.isna(value) else float(value),
                    )

            dataset.row_count = len(df)
            dataset.start_date = str(df["date"].min())
            dataset.end_date = str(df["date"].max())

            db.session.commit()

            successful_locations += 1

            if is_new:
                new_datasets += 1

        except Exception as exc:
            db.session.rollback()
            errors.append(f"{name}: {exc}")

    if successful_locations == 0:
        raise RuntimeError(
            "NASA POWER could not provide data for any configured city. "
            + " | ".join(errors)
        )

    if errors:
        print(
            "Some NASA POWER locations could not be refreshed: "
            + " | ".join(errors)
        )

    return new_datasets