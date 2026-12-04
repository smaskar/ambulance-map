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
| `102 Ambulance Inventory Nov.2026.xlsx` | District, taluka, institute, location, vehicle number, type, status, off-road reason, GPS fitted | 3,144 ambulances on 102: 3,066 on road, 78 off road (53 under repair, 25 accident). GPS fitted on 2,171. |
| `108 ambulance data.xlsx` | Vehicle number, district, base location, type, area | 940 ambulances on 108: 233 ALS, 707 BLS. No taluka, no road status. |
| 108 base-location list (937 bases, in `Doc/`) | District, taluka, base | The taluka of each 108 base. |
| `1-15 Nov 26.xlsx` (fuel card) | Vehicle number, date, litres, odometer | 4,064 fills. 1,594 ambulances on 102 bought fuel; none on 108. |

No staff column is read: not "Vehicle User Name", not driver or contact columns (SC-04). Full
registration numbers are kept in the output CSV files. The page shows each number masked: only its last
three or four digits reach the page (the owner's decision, 4 Dec 2026). A cell that is not a registration
number shows nothing.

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

Published at <https://smaskar.github.io/ambulance-map/>, from `output/index.html` in this repository
(built on 4 Dec 2026). It holds the real base names, positions and counts of the department's fleet,
and no full registration numbers or staff details. The project owner made the repository and the site
public on 4 Dec 2026, for demonstration.

The hourly 30% check, on simulated movement, is at <https://smaskar.github.io/ambulance-map/demo/>.
Every figure about movement there is invented and the page says so; see "Demonstration on invented
movement" below. The two pages link to each other from the footer; the default page is always the
one on the department's own lists.

- **Header and footer**, the same on both pages. The header carries the National Health Mission logo
  (`presence/assets/nhm.png`, placed inside the page at build time so the page stays one file) and the
  name as the NHM Maharashtra site gives it. The footer states the rule being piloted, where the
  figures come from, that vehicle numbers are masked, and that this is a pilot build and not an
  official publication. Use of the logo on a public site should be confirmed with the department.
- **Top of the page**: one sentence saying what "present" means and the 30% floor, then the figures
  of the whole state as tiles, each with a thin bar where it is a share (ambulances, and 102 on road
  against off road), one line naming the figures still awaited, and two buttons: to the district
  picker, and to the bases that are off road. On a wide screen the words sit on the left and the
  figures on the right. The same tiles appear under the map for a district or taluka once one is
  chosen. On the demonstration the headline says the movement is invented, and on a phone the
  "Simulated" mark sits beside the organisation so the name keeps one line.

- **District and taluka pickers**, above the map. Type a few letters and the list narrows. The taluka
  picker appears beside the district picker once a district is chosen. The heading of the map names
  the place shown ("Palghar district"), with links above it back up to the district and the state.
  The map, the status and the lists all follow the selection, which is kept in the address
  (`?district=Pune&taluka=Haveli`). One line above the map says what a circle is and what selecting
  it does; the longer explanation is folded under the map as "How to read this map". A district or
  taluka chosen from a list further down the page brings the reader back to the map, where the name
  of the place and the way back are.
- **Current status** of the state, the district or the taluka: ambulances assigned, 102 on road with
  the reasons for those off road, and the two figures still awaited. The line above the figures names
  the month of the inventory the road status comes from.
- **Map**, one level at a time. Every level draws the geofences: the area inside them is tinted, and
  a place takes the colour of the best base within reach, so bare map is outside every geofence
  shown. The geofence of a base that needs a look is also outlined, while there are few enough to
  read (100 for the state, 4 for a district: a district is drawn large, so its rings are large too, and
  ten of them covered Palghar). Past that, a ring is drawn for the base under the pointer.
  1. *State:* the geofences of all bases, and one circle per district. The number is its ambulances
     off road.
  2. *District:* the geofences of the district's bases, one circle per taluka, and a dot for each
     base that needs a look.
  3. *Taluka:* the geofences of the taluka's bases, and every base as a dot. Select a dot for the
     base and the reason it is off road.

  Point at the map, or tap it, and the geofence there is drawn with a short box: the name of the
  base, its service and taluka, how many ambulances it has and where they stand ("Off road (under
  repair)"), and how many other bases are within 40 km of that point. On the edge of an outlined
  geofence it is that base; elsewhere, the nearest one. The full details are in the box of a base,
  opened by selecting its dot: kind of facility, taluka and district, service, number and type of
  ambulances, their state and the reason for any off road, the masked number of each ambulance,
  whether GPS is fitted and whether the fuel card was used in the period. A short form in the
  inventory ("PHC", "SDH") is spelt out where its meaning is certain (`FACILITY_KINDS` in
  `report.py`). On a phone that box opens below the zoom buttons, which used to cover its title.

  Bases at the same spot (a village with a 102 and a 108 base, or several shown at a headquarters
  town) are set side by side; before, one dot hid the others, which was a third of all bases. A base
  with no road status is drawn hollow with a broken edge, as the legend draws it.

  Under the counts, the legend says what the shading is (within 40 km by road of a base, in the colour
  of that base) and what a ring is (the 40 km area of a base with an ambulance off road). The swatch
  beside "Shaded" is made of the colours on the map shown. The box opened by a tap goes away after a
  few seconds, so it does not stay over the dots it names.

  Names are tidied for the page only where the meaning is certain: one space before a bracket in a
  taluka name ("Nagpur (Urban)"), and a village typed in capitals put in ordinary case ("PHC,
  Amdapur"). Two spellings of one place ("Kalameshwar", "Kalmeshwar") are left as the lists give them.

  Circles that would cover one another, or cover a base that needs a look, are moved apart on screen.
  A thin line ties a moved circle to its true place.
- **Colours:** green, every ambulance on road; amber, some off road; red, all off road; grey, road
  status not reported (all of 108 today). A district, taluka or base with 108 ambulances only is
  labelled "108 only, road status not reported", so that Mumbai, where 102 does not run, does not
  read as a gap in what was reported.
- **Districts, then talukas, as ranked bars, worst first.** One bar per district or taluka: the number
  of 102 ambulances off road, with the share and the reasons beside it. Places with none off road are
  named under the bars. It can be sorted by share or by name, and shown as a table instead. The number
  beside a bar is what the bar shows: the count, or the share when the list is ordered by share. With
  hourly readings the bar is the share inside 40 km and free, against a mark at the 30% floor, lowest
  first. A district with 108 ambulances only (Mumbai) says so, in place of notes about 102 off road.
- **Why ambulances are off road** (with hourly readings: **why ambulances are not available**). The
  ambulances that are not available are grouped by cause, one panel each: the reason in the inventory
  today, or with readings outside 40 km, off road, no reading, and on a case near base. A panel gives
  the count of its cause, its share of all those not available as a bar, and then the districts (for
  the state) or the bases it applies to as ranked bars, most first. Every panel uses the same scale,
  so a bar in one compares with a bar in another. Selecting a row opens the district or shows the
  base on the map. The heading names the district or taluka shown. The largest cause comes first. On
  a wide screen the panels sit side by side; on a phone only the first starts open. The bar of the whole fleet that used to head this section is gone: it counted the 108 fleet,
  whose road status is not reported, and so read as if a quarter of the fleet were off the road.
- **As a list**, folded under the panels. For the state: the ten talukas with the largest share of 102
  ambulances off road, with a button for all of them. For a district or a taluka: its bases with an ambulance off road,
  all-off-road bases first, each with the reason. Selecting an entry moves the map.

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
| A1 | **Where the bases are.** No list holds coordinates. Each base is placed by matching its village or town name against public place lists (OpenStreetMap and GeoNames) near its taluka: 2,902 of 3,574 bases matched by name; the other 672 sit at their taluka headquarters. Matches are by name only and have not been checked on the ground (`geocode_audit.csv`). |
| A2 | **Road distance.** Straight-line distance × 1.3, so the 40 km geofence is drawn as a circle of 30.8 km. A routing source would replace this and needs a decision record first (ADR-001). |
| A3 | **Taluka spellings.** The lists spell talukas differently (448 spellings). Each spelling is matched to the public list of talukas (GeoNames, third administrative level) inside its district, and spellings that mean one taluka are counted together under the department's own commonest spelling: 357 talukas. A spelling is accepted when it is an official name (346), differs by a few letters from one official name and no other (63), shares its words with one ("Vasai Virar" and "Vasai", 13), is a town inside a taluka (12), is the district's own name (9, taken as the taluka of the district town), or is in a short list of known other names (5, `TALUKA_ALIASES` in `geocode.py`). Every decision is in `taluka_matching.csv` and has not been checked by the department. |
| A4 | **Taluka of a 108 base.** The 108 vehicle file has no taluka. It comes from the base-location list by base name. For the 16 bases not in that list the nearest taluka headquarters is used. A city base with no taluka is put in the taluka of the district town. |
| A5 | **Road status and reason.** On road or off road is the Status column of the November 2026 inventory of 102 ambulances, and the reason is its Off Road Reason column. It is the position on the day the inventory was filled, not today. An off-road ambulance with no reason in the file is counted as "Reason not stated". The 108 file has no status column. |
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

`run.py all` runs `gazetteer`, `prepare`, `fuel` and `report`, and writes to `output/`. Only the two
built pages, `output/index.html` and `output/demo/index.html`, are committed; every other file there
holds registration numbers and is git-ignored:

| File | What it is |
|---|---|
| `index.html` | The page. |
| `taluka_summary.csv` | One row per taluka: the figures behind the page. |
| `fleet.csv` | One row per ambulance: service, district, taluka, base, coordinates, road status. |
| `fuel_by_vehicle.csv` | Fuel-card activity per vehicle. |
| `geocode_audit.csv` | For each base: the place it was matched to and how close the spelling was. |
| `taluka_matching.csv` | Every taluka spelling in the lists: the taluka it was counted under, the official name, and how it was matched. |
| `sources.json` | The month of the inventory the road status comes from. |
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
python3 run.py report
```

The last line rebuilds the real page, so that it links to the demonstration.

## Publishing

`.github/workflows/pages.yml` publishes the `output/` folder with GitHub Pages whenever a built page
changes on `main`. Nothing is built on GitHub: build the pages on a machine that holds the source
files, check them, and commit them.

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
| `tests/` | 64 tests on synthetic data. |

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
- Taluka spellings resolved by an alias table, as districts are today. `taluka_matching.csv` is the
  draft of that table, once the department has checked it.
- A decision record for the road-distance source, and one for map tiles and the geocoding source
  (both are outside services, ADR-001).
