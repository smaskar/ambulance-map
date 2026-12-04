"""Find base coordinates from village and town names, using public place lists held on disk.

Nothing about the fleet leaves the machine: the place lists are downloaded once, whole, and the
matching happens here. Sources: OpenStreetMap (ODbL) and GeoNames (CC BY 4.0).

A base is located at one of three levels:
  place     its village or town was found by name near its taluka
  taluka    the village was not found; the taluka headquarters is used
  district  neither was found; the district headquarters is used
"""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches
from pathlib import Path

from .engine import straight_km

PLACE_COLUMNS = ["name", "lat", "lon", "kind", "district", "source"]
KIND_RANK = {"adm3": 0, "city": 1, "town": 2, "village": 3, "ppl": 4, "suburb": 5, "hamlet": 6}

TALUKA_RADIUS_KM = 45.0  # a village must lie this close to its taluka headquarters
DISTRICT_RADIUS_KM = 130.0  # a place with no district on record must lie this close to the district HQ
NEAR_TALUKA_CUTOFF = 0.86  # name similarity needed when the search is limited to the taluka's surroundings
DISTRICT_WIDE_CUTOFF = 0.92  # stricter when the whole district is searched
TALUKA_CUTOFF = 0.80  # looser, but a match below 0.88 must be a town, city or taluka record
TALUKA_SURE = 0.88

# GeoNames district names -> the names used in this project.
GEONAMES_DISTRICTS = {
    "Ahmadnagar": "Ahilyanagar", "Aurangabad": "Ch. Sambhajinagar", "Bid": "Beed", "Gondiya": "Gondia",
    "Osmanabad": "Dharashiv", "Raigarh": "Raigad", "Amravati Division": "Amravati", "Nagpur Division": "Nagpur",
    "Nashik Division": "Nashik", "Pune Division": "Pune", "Satara Division": "Satara", "Mumbai Suburban": "Mumbai",
}
# Talukas named after the district town, under old or new names.
DISTRICT_TOWN_NAMES = {
    "Ahilyanagar": ("AHILYANAGAR", "AHMEDNAGAR", "NAGAR"), "Ch. Sambhajinagar": ("CH SAMBHAJINAGAR", "AURANGABAD",
                                                                              "CHH SAMBHAJINAGAR"),
    "Dharashiv": ("DHARASHIV", "OSMANABAD"), "Mumbai": ("MUMBAI", "MUMBAI CITY", "MUMBAI SUBURBAN"),
    "Pune": ("PUNE", "PUNE CITY", "HAVELI"), "Raigad": ("ALIBAG", "ALIBAUG"), "Sindhudurg": ("OROS", "ORAS"),
}
# Words that describe the facility, not the place, in a 108 base name.
FACILITY_WORDS = {
    "RURAL", "PRIMARY", "SUB", "SUBDISTRICT", "DISTRICT", "HOSPITAL", "HOSITAL", "PHC", "RH", "SDH", "DH", "CIVIL",
    "WOMEN", "WOMENS", "GENERAL", "MUNICIPAL", "MATERNITY", "HEALTH", "URBAN", "CENTER", "CENTRE", "RAILWAY",
    "STATION", "POLICE", "HIGHWAY", "NAKA", "TOLL", "COTTAGE", "TRAUMA", "GOVERNMENT", "GOVT", "MEDICAL", "COLLEGE",
    "UHC", "UPHC", "DISPENSARY", "CORPORATION", "FIRE", "BUS", "STAND", "DEPOT", "OFFICE", "LOCATION",
}


def name_key(name: str) -> str:
    """Letters only, with the commonest transliteration differences removed."""
    text = re.sub(r"\bRLY\b", "RAILWAY", str(name).upper())
    text = re.sub(r"\bBZ\b", "BAZAR", text)
    key = re.sub(r"[^A-Z]", "", text)
    key = key.replace("W", "V").replace("AA", "A").replace("EE", "I").replace("OO", "U").replace("PH", "F")
    return re.sub(r"GA(OV|V|UN)$", "GAON", key)


def place_from_base_name(base: str) -> list[str]:
    """Candidate place names in a base such as 'Khodala Primary Health Center': ['Khodala']."""
    words = re.findall(r"[A-Za-z]+", base)
    leading = []
    for word in words:
        if word.upper() in FACILITY_WORDS:
            break
        leading.append(word)
    candidates = []
    if leading:
        candidates.append(" ".join(leading))
        if len(leading) > 1:
            candidates.append(" ".join(leading[:2]))
            candidates.append(leading[0])
    return list(dict.fromkeys(candidates))


@dataclass(frozen=True)
class Place:
    name: str
    key: str
    lat: float
    lon: float
    kind: str
    district: str  # empty when the source does not say


@dataclass(frozen=True)
class Located:
    lat: float
    lon: float
    level: str  # place, taluka or district
    matched: str  # the place name that was matched, for review
    similarity: float


@dataclass(frozen=True)
class Taluka:
    """One taluka from the public list, with every spelling that list gives for it."""
    names: tuple[str, ...]
    lat: float
    lon: float


TALUKA_NAME_MATCH = 0.82  # a department spelling this close to an official name is that taluka ...
TALUKA_NAME_MARGIN = 0.05  # ... provided no other taluka in the district is nearly as close
TALUKA_LOOSE_MATCH = 0.70  # a looser match is accepted only when it stands well clear of every other taluka
TALUKA_LOOSE_MARGIN = 0.15
TALUKA_QUALIFIERS = {"RURAL", "URBAN", "GRAMIN", "CITY", "TALUKA", "TAHSIL", "HQ"}
# Names the department uses that the public list spells quite differently. District, spelling -> official name.
# In the application this would be an alias table, as districts have today.
TALUKA_ALIASES = {
    ("Chandrapur", "BHARMPURI"): "Brahmapuri", ("Gadchiroli", "WADSA"): "Desaiganj",
    ("Mumbai", "MUMBAI CITY"): "Mumbai", ("Mumbai", "MUMBAI SUBURBAN"): "Mumbai Suburban District",
    ("Satara", "JAWALI"): "Jaoli", ("Sindhudurg", "ORAS"): "Kudal", ("Sindhudurg", "OROS"): "Kudal",
}


def _word_keys(name: str) -> frozenset[str]:
    words = (name_key(word) for word in re.findall(r"[A-Za-z]+", name) if word.upper() not in TALUKA_QUALIFIERS)
    return frozenset(word for word in words if word)


def load_places(path: Path) -> list[Place]:
    with open(path, newline="", encoding="utf-8") as handle:
        return [Place(row["name"], name_key(row["name"]), float(row["lat"]), float(row["lon"]), row["kind"],
                      row["district"]) for row in csv.DictReader(handle) if name_key(row["name"])]


class _Pool:
    """A set of places searchable by name."""

    def __init__(self, places: list[Place]):
        self.by_key: dict[str, list[Place]] = defaultdict(list)
        for place in places:
            self.by_key[place.key].append(place)
        self.keys = list(self.by_key)

    def find(self, key: str, cutoff: float) -> list[tuple[float, Place]]:
        if key in self.by_key:
            return [(1.0, place) for place in self.by_key[key]]
        if len(key) < 5:  # short names match too many things by accident
            return []
        found = []
        for other in get_close_matches(key, self.keys, n=5, cutoff=cutoff):
            if other[0] != key[0]:
                continue
            similarity = SequenceMatcher(None, key, other).ratio()
            found.extend((similarity, place) for place in self.by_key[other])
        return found


class Geocoder:
    CELL = 0.25  # degrees

    def __init__(self, places: list[Place], district_anchors: dict[str, tuple[float, float]]):
        self.anchors = district_anchors
        self.places = places
        self.grid: dict[tuple[int, int], list[Place]] = defaultdict(list)
        for place in places:
            self.grid[self._cell(place.lat, place.lon)].append(place)
        self._district_pools: dict[str, _Pool] = {}
        self._taluka_pools: dict[tuple[str, str], _Pool] = {}
        self._taluka_points: dict[tuple[str, str], Located | None] = {}
        self._official: dict[str, list[Taluka]] = {}

    def _cell(self, lat: float, lon: float) -> tuple[int, int]:
        return int(lat // self.CELL), int(lon // self.CELL)

    def _near(self, lat: float, lon: float, km: float) -> list[Place]:
        reach = int(km / 111.0 / self.CELL) + 2
        row, column = self._cell(lat, lon)
        return [place for r in range(row - reach, row + reach + 1) for c in range(column - reach, column + reach + 1)
                for place in self.grid.get((r, c), ()) if straight_km(lat, lon, place.lat, place.lon) <= km]

    def _district_pool(self, district: str) -> _Pool:
        if district not in self._district_pools:
            anchor = self.anchors[district]
            self._district_pools[district] = _Pool(
                [p for p in self._near(*anchor, DISTRICT_RADIUS_KM) if p.district in ("", district)]
                + [p for p in self.places if p.district == district
                   and straight_km(*anchor, p.lat, p.lon) > DISTRICT_RADIUS_KM])
        return self._district_pools[district]

    def official_talukas(self, district: str) -> list[Taluka]:
        """The talukas of a district in the public list. Spellings that share a position are one taluka."""
        if district not in self._official:
            groups: dict[tuple[float, float], list[str]] = defaultdict(list)
            for place in self.places:
                if place.kind == "adm3" and place.district == district:
                    groups[(round(place.lat, 3), round(place.lon, 3))].append(place.name)
            self._official[district] = [Taluka(tuple(sorted(set(names))), lat, lon)
                                        for (lat, lon), names in sorted(groups.items())]
        return self._official[district]

    def match_taluka(self, district: str, spelling: str) -> tuple[Taluka | None, str]:
        """Which official taluka a department spelling means, and how that was decided.

        exact   the spelling is one of the official names
        alias   the spelling is in TALUKA_ALIASES
        close   it differs by a few letters from one official name and from no other
        part    it shares its words with one official name ("Vasai Virar" and "Vasai")
        nearby  it is a town or village; the taluka is the one whose headquarters is nearest
        """
        talukas = self.official_talukas(district)
        alias = TALUKA_ALIASES.get((district, " ".join(re.findall(r"[A-Za-z]+", spelling)).upper()))
        spelling = alias or spelling
        letters = " ".join(re.findall(r"[A-Za-z]+", spelling)).upper()
        key = name_key(spelling)
        if not talukas or not key:
            return None, "unmatched"
        scored = sorted(((max(SequenceMatcher(None, key, name_key(name)).ratio() for name in taluka.names), index)
                         for index, taluka in enumerate(talukas)), reverse=True)
        best, runner_up = scored[0], scored[1] if len(scored) > 1 else (0.0, -1)
        if best[0] >= 0.999:
            return talukas[best[1]], "alias" if alias else "exact"
        if best[0] >= TALUKA_NAME_MATCH and best[0] - runner_up[0] >= TALUKA_NAME_MARGIN:
            return talukas[best[1]], "close"
        # The district's own name ("Solapur HQ", "Ch. Sambhajinagar"): the taluka of the district town.
        plain = " ".join(word for word in letters.split() if word not in TALUKA_QUALIFIERS)
        town_names = {district.upper(), " ".join(re.findall(r"[A-Z]+", district.upper())),
                      *DISTRICT_TOWN_NAMES.get(district, ())}
        if plain in town_names or letters in town_names:
            return self.district_town_taluka(district), "district town"
        # Shared words, leaving out the district's name where it is only a label ("Khed_Pune").
        words = _word_keys(spelling)
        own = _word_keys(district)
        if words - own:
            words = words - own
        sharing = [taluka for taluka in talukas
                   if words and any(words <= _word_keys(name) or _word_keys(name) <= words
                                    for name in taluka.names if _word_keys(name))]
        if len(sharing) == 1:
            return sharing[0], "part"
        first_letters = {name_key(name)[:1] for name in talukas[best[1]].names}
        if (best[0] >= TALUKA_LOOSE_MATCH and best[0] - runner_up[0] >= TALUKA_LOOSE_MARGIN
                and key[:1] in first_letters):
            return talukas[best[1]], "close"
        found = self.locate(district, "", [re.sub(r"\([^)]*\)", " ", spelling)])
        if found.level == "place":
            nearest = min(talukas, key=lambda taluka: straight_km(found.lat, found.lon, taluka.lat, taluka.lon))
            if straight_km(found.lat, found.lon, nearest.lat, nearest.lon) <= TALUKA_RADIUS_KM:
                return nearest, "nearby"
        return None, "unmatched"

    def district_town_taluka(self, district: str) -> Taluka | None:
        """The official taluka whose position is nearest the district headquarters."""
        talukas = self.official_talukas(district)
        if not talukas:
            return None
        anchor = self.anchors[district]
        return min(talukas, key=lambda taluka: straight_km(*anchor, taluka.lat, taluka.lon))

    def set_taluka_point(self, district: str, name: str, taluka: Taluka) -> None:
        """Tell the geocoder where a taluka is, so bases are searched for around the right headquarters."""
        self._taluka_points[(district, name)] = Located(taluka.lat, taluka.lon, "taluka", taluka.names[0], 1.0)
        self._taluka_pools.pop((district, name), None)

    def taluka_point(self, district: str, taluka: str) -> Located | None:
        """The taluka headquarters, found by the taluka's own name inside the district."""
        cache_key = (district, taluka)
        if cache_key not in self._taluka_points:
            self._taluka_points[cache_key] = self._find_taluka(district, taluka)
        return self._taluka_points[cache_key]

    def _find_taluka(self, district: str, taluka: str) -> Located | None:
        plain = re.sub(r"\([^)]*\)", " ", taluka.upper())  # "Thane (Malad Malwani)" -> "Thane"
        plain = re.sub(r"\b(RURAL|URBAN|GRAMIN|CITY|NORTH|SOUTH|EAST|WEST)\b", " ", plain)
        plain = " ".join(re.findall(r"[A-Z]+", plain)) or taluka.upper()
        names = DISTRICT_TOWN_NAMES.get(district, (district.upper(),))
        if " ".join(re.findall(r"[A-Z]+", taluka.upper())) in names or plain in names or plain == district.upper():
            return Located(*self.anchors[district], "taluka", district, 1.0)
        pool = self._district_pool(district)
        found = pool.find(name_key(plain), TALUKA_CUTOFF)
        if not found and " " in plain:  # "Morgaon Arjuni" is listed as "Arjuni Morgaon"
            found = pool.find(name_key(" ".join(reversed(plain.split()))), TALUKA_CUTOFF)
        found = [item for item in found if item[0] >= TALUKA_SURE or KIND_RANK.get(item[1].kind, 9) <= 2]
        if not found:
            return None
        anchor = self.anchors[district]
        similarity, place = min(found, key=lambda item: (item[0] < 0.999, KIND_RANK.get(item[1].kind, 9), -item[0],
                                                          straight_km(*anchor, item[1].lat, item[1].lon)))
        return Located(place.lat, place.lon, "taluka", place.name, similarity)

    def locate(self, district: str, taluka: str, names: list[str]) -> Located:
        """Best position for a base whose village or town may be any of ``names``."""
        centre = self.taluka_point(district, taluka)
        taluka_key = name_key(taluka)
        for position, name in enumerate(names):
            key = name_key(name)
            if not key:
                continue
            exact_only = position > 0  # a shortened name ("Mohit" from "Mohit Wadgaon") must match exactly
            if centre is not None and key == taluka_key:
                return Located(centre.lat, centre.lon, "place", centre.matched, 1.0)  # the taluka town itself
            if centre is not None:
                pool_key = (district, taluka)
                if pool_key not in self._taluka_pools:
                    self._taluka_pools[pool_key] = _Pool(self._near(centre.lat, centre.lon, TALUKA_RADIUS_KM))
                found = self._taluka_pools[pool_key].find(key, NEAR_TALUKA_CUTOFF)
                origin = (centre.lat, centre.lon)
            else:
                found = self._district_pool(district).find(key, DISTRICT_WIDE_CUTOFF)
                origin = self.anchors[district]
            if exact_only:
                found = [item for item in found if item[0] >= 0.999]
            if found:
                similarity, place = min(found, key=lambda item: (-item[0], straight_km(*origin, item[1].lat, item[1].lon),
                                                                  KIND_RANK.get(item[1].kind, 9)))
                return Located(place.lat, place.lon, "place", place.name, similarity)
        if centre is not None:
            return Located(centre.lat, centre.lon, "taluka", centre.matched, centre.similarity)
        return Located(*self.anchors[district], "district", district, 1.0)


def build_places(osm_tsv: Path, geonames_txt: Path, admin2_txt: Path, state_code: str = "16") -> list[list]:
    """One compact place list from the two downloads. Names not in Latin script are skipped."""
    rows: list[list] = []
    ascii_name = re.compile(r"^[A-Za-z][A-Za-z .'()\-]*$")

    with open(osm_tsv, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            name = (row.get("name:en") or "").strip() or (row.get("name") or "").strip()
            if ascii_name.match(name) and row.get("place") in KIND_RANK:
                rows.append([name, row["@lat"], row["@lon"], row["place"], "", "osm"])

    districts = {}
    with open(admin2_txt, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if parts[0].startswith(f"IN.{state_code}."):
                districts[parts[0].split(".")[2]] = GEONAMES_DISTRICTS.get(parts[2], parts[2])

    with open(geonames_txt, encoding="utf-8") as handle:
        for line in handle:
            p = line.rstrip("\n").split("\t")
            if p[10] != state_code:
                continue
            if p[6] == "P":
                kind = "town" if p[7] in ("PPLA", "PPLA2", "PPLA3", "PPLC") else "ppl"
            elif p[7] == "ADM3":
                kind = "adm3"
            else:
                continue
            names = {p[1], p[2]} | {alt for alt in p[3].split(",") if ascii_name.match(alt)}
            for name in sorted(n for n in names if ascii_name.match(n)):
                rows.append([name, p[4], p[5], kind, districts.get(p[11], ""), "geonames"])
    return rows
