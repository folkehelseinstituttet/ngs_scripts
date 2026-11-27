"""Read avian influenza metadata and prepare the TSV consumed by Augur."""

import csv
from datetime import date
import re
import sys


UNKNOWN = {"", "?", "na", "n/a", "unknown", "nan", "null", "none"}
AINF_REQUIRED = [
    ("KEY",), ("Collection_Date", "PROVE_TATT"), ("Subtype", "NGS_SEKVENS_RESULTAT"),
    ("GISAID_HOST",), ("GISAID_LOCATION", "PASIENT_FYLKE_NAME"),
]
REGIONS = {"Africa", "Asia", "Europe", "North America", "South America", "Oceania", "Antarctica"}
COUNTRY_REGION = {"USA": "North America", "Canada": "North America", "China": "Asia",
                  "Belgium": "Europe", "Egypt": "Africa", "Germany": "Europe", "Iran": "Asia"}
COUNTRY_ALIASES = {"United States": "USA", "Usa": "USA", "Russian Federation": "Russia"}


def tree_strain_name(strain):
    """Replace the two characters Augur cannot round-trip through Newick."""
    return strain.replace("'", "_").replace("\\", "_")


def first_value(row, *columns):
    for column in columns:
        value = " ".join(row.get(column, "").split())
        if value.lower() not in UNKNOWN:
            return value
    return ""


def ainf_metadata_row(row):
    location = first_value(row, "GISAID_LOCATION", "PASIENT_FYLKE_NAME")
    parts = [part.strip() for part in location.split("/")]
    if parts[0] in REGIONS:
        region, country, division = (parts + ["", ""])[:3]
        locality = " / ".join(parts[3:])
    else:
        country, _, locality = location.partition(":")
        country, division = country.strip(), ""
        region = COUNTRY_REGION.get(country, "")
    country = COUNTRY_ALIASES.get(country, country)
    collected = first_value(row, "Collection_Date", "PROVE_TATT")
    # Keep year-only and year-month dates at their original precision.
    if re.fullmatch(r"\d{4}", collected):
        collected += "-XX-XX"
    elif re.fullmatch(r"\d{4}-\d{2}", collected):
        collected += "-XX"
    try:
        date.fromisoformat(collected.replace("XX", "01"))
    except ValueError:
        collected = "XXXX-XX-XX"
    return {
        "strain": "_".join(row["KEY"].split()), "virus": "avian_flu",
        "isolate_id": first_value(row, "GISAID_ISOLATE_ID"), "date": collected,
        "region": region, "country": country, "division": division, "location": locality.strip(),
        "host": first_value(row, "GISAID_HOST"), "domestic_status": first_value(row, "GISAID_DOMESTIC_STATUS"),
        "subtype": first_value(row, "Subtype", "NGS_SEKVENS_RESULTAT"),
    }


def read_metadata(metadata):
    # Some raw AINF exports include large quoted fields in addition to metadata.
    csv.field_size_limit(sys.maxsize)
    with metadata.open(encoding="utf-8-sig", newline="") as handle:
        is_csv = metadata.suffix.lower() == ".csv"
        reader = csv.DictReader(handle, delimiter="," if is_csv else "\t")
        columns = reader.fieldnames or []
        if len(columns) != len(set(columns)):
            raise ValueError("Duplicate metadata column names")
        raw_ainf = is_csv and "KEY" in columns and "strain" not in columns
        if raw_ainf:
            missing = [" or ".join(group) for group in AINF_REQUIRED if not set(group).intersection(columns)]
        else:
            if "virus_subtype" in columns and "subtype" not in columns:
                columns = [*columns, "subtype"]
            required = {"strain", "date", "region", "country", "division", "host", "subtype"}
            missing = sorted(required - set(columns))
        if missing:
            raise ValueError("Missing metadata columns: " + ", ".join(missing))
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Metadata row ending at line {reader.line_num} has a different number of fields than the header")
            rows.append(ainf_metadata_row(row) if raw_ainf else row)
    if not rows:
        raise ValueError("Metadata has no records")
    if raw_ainf:
        columns = list(rows[0])
    strains = [row["strain"].strip() for row in rows]
    if any(not strain or any(c.isspace() for c in strain) for strain in strains):
        raise ValueError("Strain identifiers must be nonempty and contain no whitespace")
    if len(strains) != len(set(strains)):
        raise ValueError("Duplicate strain identifiers in metadata")
    originals = {}
    for strain in strains:
        tree_name = tree_strain_name(strain)
        if tree_name in originals:
            raise ValueError(f"Metadata strains {originals[tree_name]!r} and {strain!r} both map to tree name {tree_name!r}")
        originals[tree_name] = strain
        if tree_name != strain:
            print(f"Tree strain name: {strain!r} -> {tree_name!r}")

    # Keep every existing field, particularly the already-separated geography.
    # Retain subtype for Auspice and add the field used by the subtype queries.
    for name in ("virus_subtype", "gisaid_clade", "genoflu"):
        if name not in columns:
            columns.append(name)
    # The upstream clade-labeling script expects strain in the first column.
    columns = ["strain"] + [column for column in columns if column != "strain"]
    for row in rows:
        if "subtype" not in row:
            row["subtype"] = row["virus_subtype"]
        row["strain"] = row["strain"].strip()
        for key in columns[1:]:
            value = row.get(key, "").strip()
            row[key] = "unknown" if value.lower() in UNKNOWN else value
        subtype = re.sub(r"^A\s*/\s*", "", row["subtype"].upper())
        row["virus_subtype"] = subtype if subtype != "UNKNOWN" else "unknown"
        row["subtype"] = row["virus_subtype"]
        if row["date"].lower() == "unknown" or row["date"].upper().startswith("XXXX"):
            row["date"] = "XXXX-XX-XX"

    return columns, rows


def check_subtypes(rows, matched_ids, label):
    summaries = []
    for subtype in ("H5N1", "H5N5"):
        matched = [row for row in rows if row["virus_subtype"] == subtype and row["strain"] in matched_ids]
        eligible = sum(bool(re.match(r"\d{4}", row["date"])) and int(row["date"][:4]) >= 2024 for row in matched)
        if not eligible:
            raise ValueError(f"No matched {subtype} {label} records dated 2024 or later")
        summaries.append(f"Matched {subtype} {label}: {len(matched)}; dated 2024 onward: {eligible} before other build filters")
    return summaries


def write_metadata(output, columns, rows):
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t")
        writer.writeheader()
        writer.writerows({**row, "strain": tree_strain_name(row["strain"])} for row in rows)
