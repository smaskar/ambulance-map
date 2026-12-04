"""Fuel-card transactions: what each vehicle bought and how far it ran between fills.

This is real, time-stamped activity, but it is not position data: the file names the fuel outlet,
not where it is. So it shows how much an ambulance moved, not how far from its base it went.

Reads: vehicle number, transaction date, volume, odometer. Nothing else (SC-04).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

FUEL_COLUMNS = ["vehicle_no", "fills", "litres", "first_fill", "last_fill", "km", "km_per_day"]
MAX_KM_PER_DAY = 1000.0  # an odometer jump beyond this is treated as a typing error


def _registration(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def summarise(transactions: list[tuple[str, datetime, float, float | None]]) -> list[list]:
    """One row per vehicle from (vehicle_no, at, litres, odometer or None) transactions.

    km and km_per_day are filled only when the vehicle has two odometer readings at least a day apart
    that do not run backwards or imply an impossible distance.
    """
    by_vehicle: dict[str, list] = defaultdict(list)
    for vehicle_no, at, litres, odometer in transactions:
        by_vehicle[vehicle_no].append((at, litres, odometer))
    rows = []
    for vehicle_no in sorted(by_vehicle):
        items = sorted(by_vehicle[vehicle_no], key=lambda item: item[0])
        readings = [(at, odometer) for at, _litres, odometer in items if odometer]
        km = km_per_day = ""
        if len(readings) >= 2:
            days = (readings[-1][0] - readings[0][0]).total_seconds() / 86400
            distance = readings[-1][1] - readings[0][1]
            if days >= 1 and 0 <= distance <= MAX_KM_PER_DAY * days:
                km, km_per_day = round(distance), round(distance / days, 1)
        rows.append([vehicle_no, len(items), round(sum(item[1] for item in items), 2), items[0][0].isoformat(),
                     items[-1][0].isoformat(), km, km_per_day])
    return rows


def read_transactions(xlsx: Path) -> tuple[list[tuple[str, datetime, float, float | None]], str]:
    """Transactions and the period line from a 'Customer Transaction Details' export."""
    from openpyxl import load_workbook

    transactions, period, columns = [], "", None
    for row in load_workbook(xlsx, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True):
        if not row:
            continue
        cells = [str(cell or "").strip() for cell in row]
        if columns is None:
            if cells[0] == "Period" and len(cells) > 1:
                period = cells[1]
            if "Vehicle Number" in cells and "Transaction Date" in cells:
                columns = {name: cells.index(name) for name in ("Vehicle Number", "Transaction Date", "Volume(Ltr.)")}
                columns["Odometer Reading"] = cells.index("Odometer Reading") if "Odometer Reading" in cells else None
            continue
        try:
            at = datetime.strptime(cells[columns["Transaction Date"]], "%d-%m-%Y %H:%M:%S")
            litres = float(cells[columns["Volume(Ltr.)"]])
        except (ValueError, IndexError):
            continue  # totals and blank lines
        vehicle_no = _registration(cells[columns["Vehicle Number"]])
        odometer = None
        if columns["Odometer Reading"] is not None and re.fullmatch(r"\d+(\.\d+)?", cells[columns["Odometer Reading"]]):
            odometer = float(cells[columns["Odometer Reading"]]) or None
        if vehicle_no:
            transactions.append((vehicle_no, at, litres, odometer))
    return transactions, period
