# Ambulance presence pilot: proof of concept

One page: a map with a 40 km geofence around every ambulance base, colour-coded by status, and the
current status of the district you select.

**It runs on the department's own files. Nothing on the page is simulated.** The files hold the
fleets, their bases, road status and fuel-card activity. They do not hold where each ambulance was
each hour or whether it was free. So the page shows road status today, and shows "inside 40 km and
free" as **data awaited** until an hourly feed is supplied.

This pilot is kept apart from the dashboard application on purpose. See "Moving into the application".

## The rule

Agreed with the project owner on 4 Dec 2026:

- Present means within 40 km by road of the ambulance's own assigned base **and** free to take a call.
- The total is every ambulance assigned to the taluka, on road or not.
- Checked every hour, grouped by taluka.
- Pooled check: 102, 108 and 104 together must reach 30%.
- 108 check: 108 alone must reach a higher floor.
- Ambulances from another area entering a taluka are a later phase.
- The ambulance inventory is the 102 fleet. The 108 list is the whole 108 fleet.

## The data used

All from the shared Transport folder. They are not in this repository: put them in a `Doc/` folder
beside `run.py` (the four Transport-folder files in `Doc/drive-transport/`). `Doc/` is git-ignored.

| File | What is read | What it gives |
|---|---|---|
| `102 Ambulance Inventory Nov.2026.xlsx` | District, taluka, institute, location, vehicle number, type, status, GPS fitted | 3,144 ambulances on 102: 3,066 on road, 78 off road. GPS fitted on 2,171. |
| `108 ambulance data.xlsx` | Vehicle number, district, base location, type, area | 940 ambulances on 108: 233 ALS, 707 BLS. No taluka, no road status. |
| 108 base-location list (937 bases, in `Doc/`) | District, taluka, base | The taluka of each 108 base. |
| `1-15 Nov 26.xlsx` (fuel card) | Vehicle number, date, litres, odometer | 4,064 fills. 1,594 ambulances on 102 bought fuel; none on 108. |

No staff column is read: not "Vehicle User Name", not driver or contact columns (SC-04). Registration
numbers are kept in the output CSV files and are not put on the page.

## What the files cannot answer

The 30% rule needs these, and no file supplied so far holds them:

1. **Hourly position of each ambulance.** The inventory says most 102 ambulances have GPS fitted in
   the 102 software, so that system is the likely source. For 108 it is the operator's tracking system.
2. **Free or on a case, each hour.** From the 102 and 108 dispatch systems.
3. **Road status of 108 ambulances.**
4. **The 104 fleet.** No list has been supplied.
5. **The floor for 108.** The rule says higher than 30%; no number has been given.

The fuel-card file is real, time-stamped activity, but it names the fuel outlet without a location.
It shows that an ambulance moved, not how far from its base it went.

## The page

`output/index.html`. The copy in this repository was built on 4 Dec 2026. Download it and open it in
a browser; it needs an internet connection for the map. It holds the real base names, positions and
counts of the department's fleet, and no registration numbers or staff details. Keep the repository
private unless the department agrees to publish it.

- **District and taluka pickers**, above the map. Type a few letters and the list narrows; the taluka
  list follows the district. The map, the status and the lists all follow the selection, which is
  kept in the address (`?district=Pune&taluka=Haveli`).
- **Current status** of the state, the district or the taluka: ambulances assigned, 102 on road, and the two
  figures still awaited.
- **Map**, one level at a time, so it never shows more than a few dozen marks:
  1. *State:* one circle per district. The number is its ambulances off road.
  2. *District:* one circle per taluka, and a geofence only for each base that needs a look.
  3. *Taluka:* every base as a dot. The area inside the geofences is tinted; a base that needs a look
     has its geofence outlined. Select a dot for the base.
- **Colours:** green, every ambulance on road; amber, some off road; red, all off road; grey, road
  status not reported (all of 108 today).
- **Talukas** of the district, and the **bases with an ambulance off road**. Selecting either moves the map.

The geofence is 40 km by road. Road distance is taken as straight-line distance × 1.3, so the circle
is drawn at 30.8 km.

The map loads Leaflet from cdnjs and tiles from OpenStreetMap, so it needs an internet connection.
Without one the page says so and the figures and tables still work.

## Assumptions

The page does not list these; this file is their home. Each one stands until real data or a decision
replaces it.

**On the department's lists (what the page shows today):**

| | Assumption |
|---|---|
| A1 | **Where the bases are.** No list holds coordinates. Each base is placed by matching its village or town name against public place lists (OpenStreetMap and GeoNames) near its taluka: 2,887 of 3,575 bases matched by name, 680 sit at their taluka headquarters, 8 city bases at the district headquarters. Matches are by name only and have not been checked on the ground (`geocode_audit.csv`). |
| A2 | **Road distance.** Straight-line distance × 1.3, so the 40 km geofence is drawn as a circle of 30.8 km. A routing source would replace this and needs a decision record first (ADR-001). |
| A3 | **Taluka spellings.** The lists spell talukas differently. Spellings at least 85% alike within a district are treated as one taluka. Some true matches are still missed (410 talukas found; the state has fewer). |
| A4 | **Taluka of a 108 base.** The 108 vehicle file has no taluka. It comes from the base-location list by base name (916 of 940). For the other 24 the nearest taluka headquarters is used. |
| A5 | **Road status.** On road or off road is the Status column of the November 2026 inventory of 102 ambulances. It is the position on the day the inventory was filled, not today. The 108 file has no status column. |
| A6 | **Fuel-card activity.** An ambulance counts as fuelled when its registration number is in the fuel-card file. Distance per day needs two odometer entries at least a day apart; entries that run backwards or imply more than 1,000 km a day are left out. Fuel outlets have no location in the file, so this is not position data. |

**Added when hourly readings are supplied:**

| | Assumption |
|---|---|
| A7 | **What an hourly check reads.** The ambulance's latest reading from the hour before the check. An ambulance with no reading in that hour counts as not present. |
| A8 | **Free to take a call.** The tracking or dispatch system reports `FREE`, `BUSY` or `OFF_ROAD`. Only `FREE` counts. |
| A9 | **The 108 floor.** 50%. No number has been given. With two or three ambulances in most talukas, 50% is the lowest floor that differs from the pooled rule. It is a setting: `--floor-108`. |
| A10 | **A taluka with one service.** The pooled check uses whatever is assigned there. The 108 check applies only where 108 has ambulances. |

## Run it

Needs Python 3.11 or later, and `openpyxl` for the steps that read the Excel files. The `gazetteer`
step needs the internet once.

```bash
python3 run.py all
python3 -m unittest discover -s tests -t .
```

`run.py all` runs `gazetteer`, `prepare`, `fuel` and `report`, and writes to `output/`. Only the built
page, `output/index.html`, is committed; every other file there is git-ignored:

| File | What it is |
|---|---|
| `index.html` | The page. |
| `taluka_summary.csv` | One row per taluka: the figures behind the page. |
| `fleet.csv` | One row per ambulance: service, district, taluka, base, coordinates, road status. |
| `fuel_by_vehicle.csv` | Fuel-card activity per vehicle. |
| `geocode_audit.csv` | For each base: the place it was matched to and how close the spelling was. |
| `merged_taluka_spellings.csv` | Which spellings were treated as the same taluka. |
| `places.csv` | Maharashtra place names with coordinates, from the two public downloads. |
| `rejected_rows.csv` | Input rows that failed checks. |

To view the page:

```bash
python3 -m http.server 8791 --bind 127.0.0.1 --directory output
```

## When the hourly feed arrives

One more file is needed, in the format of `templates/readings_template.csv`, at least one row per
ambulance per hour:

| Column | Meaning |
|---|---|
| `vehicle_no` | Registration number, as in `fleet.csv` |
| `at` | Date and time of the reading, for example `2026-11-23T10:00:00` |
| `lat`, `lon` | Position at that time |
| `status` | `FREE`, `BUSY` or `OFF_ROAD` |

```bash
python3 run.py report --readings real_readings.csv --measured
```

The same page then colours each geofence by what its ambulances were doing at the latest hourly
check (inside and free, inside on a case, outside, off road, no reading), and shows per taluka
whether the 30% floor and the 108 floor were met.

`--measured` says the readings are real. Without it the page is marked as simulated and is written
to `output/demo/`, so it never replaces the page on real data.

### Demonstration on invented movement

Not part of `run.py all`. It exists only to show the hourly check working before the feed arrives:

```bash
python3 run.py simulate
python3 run.py report --readings output/demo/simulated_readings.csv
```

## Geocoding

`gazetteer` downloads two public place lists, whole, and keeps them in `output/`:

- GeoNames, India file (`download.geonames.org`, CC BY 4.0).
- OpenStreetMap towns and villages in Maharashtra, through the Overpass API (ODbL).

Matching happens on this machine. No base name, village name or other fleet detail is sent anywhere.

## What is in the folder

| Path | Purpose |
|---|---|
| `presence/engine.py` | The rule. Pure calculation, no files. |
| `presence/files.py` | Reads the fleet and readings files; reports bad rows. |
| `presence/fleet.py` | Builds the fleet from the department's lists. |
| `presence/fuel.py` | Fuel-card activity per vehicle. |
| `presence/geocode.py` | Places bases by village name against the public place lists. |
| `presence/report.py`, `page_template.html` | Figures and the page. |
| `presence/simulate.py` | Invents a week of readings, for the demonstration only. |
| `tests/` | 49 tests on synthetic data. |

## Open questions

1. Who can supply hourly position and free or busy status: the 102 software for 102, the operator
   for 108?
2. The 108 floor. 50% is assumed.
3. Talukas with one 108 ambulance fail the 108 check every hour that ambulance is on a case. Should
   they be judged differently?
4. Road status for 108, and a fleet list for 104.
5. A road-distance source.
6. Real base coordinates. Geocoding by name is a stopgap.

## Moving into the application

Not done here. When the feed is confirmed, the work would be:

- Flyway migrations for base coordinates, a service column on vehicles, and an hourly reading table.
- A `RegisterImporter` for each file, so uploads keep preview, confirm, row errors and district scope.
- Counts per month and district in `SnapshotService.COUNTS`; ratios stay out of `metric_snapshot`.
- A row in `metric_definition` and a test that recomputes the figure.
- Taluka spellings resolved by an alias table, as districts are today.
- A decision record for the road-distance source, and one for map tiles and the geocoding source
  (both are outside services, ADR-001).
