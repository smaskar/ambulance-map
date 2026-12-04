"""Read and write the two input files. A bad row is reported, never silently dropped (BE-06)."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .engine import SERVICES, STATUSES, Ambulance, Reading

FLEET_COLUMNS = ["vehicle_no", "service", "district", "taluka", "base_name", "base_lat", "base_lon"]
READING_COLUMNS = ["vehicle_no", "at", "lat", "lon", "status"]


@dataclass(frozen=True)
class RowError:
    file: str
    row: int
    reason: str


def _coordinate(row: dict, lat_key: str, lon_key: str) -> tuple[float, float]:
    lat, lon = float(row[lat_key]), float(row[lon_key])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("coordinate out of range")
    return lat, lon


def load_fleet(path: Path) -> tuple[list[Ambulance], list[RowError]]:
    fleet, errors, seen = [], [], set()
    with open(path, newline="", encoding="utf-8") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            try:
                vehicle_no = (row["vehicle_no"] or "").strip().upper()
                service = (row["service"] or "").strip()
                if not vehicle_no:
                    raise ValueError("vehicle_no is empty")
                if vehicle_no in seen:
                    raise ValueError("vehicle_no appears twice")
                if service not in SERVICES:
                    raise ValueError(f"service must be one of {', '.join(SERVICES)}")
                district, taluka = row["district"].strip(), row["taluka"].strip()
                if not district or not taluka:
                    raise ValueError("district or taluka is empty")
                lat, lon = _coordinate(row, "base_lat", "base_lon")
            except (KeyError, ValueError, AttributeError) as problem:
                errors.append(RowError(path.name, number, str(problem)))
                continue
            seen.add(vehicle_no)
            fleet.append(Ambulance(vehicle_no, service, district, taluka, (row.get("base_name") or "").strip(), lat, lon))
    return fleet, errors


def load_readings(path: Path) -> tuple[list[Reading], list[RowError]]:
    readings, errors = [], []
    with open(path, newline="", encoding="utf-8") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            try:
                vehicle_no = (row["vehicle_no"] or "").strip().upper()
                status = (row["status"] or "").strip().upper()
                if not vehicle_no:
                    raise ValueError("vehicle_no is empty")
                if status not in STATUSES:
                    raise ValueError(f"status must be one of {', '.join(STATUSES)}")
                at = datetime.fromisoformat(row["at"].strip())
                lat, lon = _coordinate(row, "lat", "lon")
            except (KeyError, ValueError, AttributeError) as problem:
                errors.append(RowError(path.name, number, str(problem)))
                continue
            readings.append(Reading(vehicle_no, at, lat, lon, status))
    return readings, errors


def write_rows(path: Path, columns: list[str], rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        writer.writerows(rows)
