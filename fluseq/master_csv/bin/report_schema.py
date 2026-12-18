#!/usr/bin/env python3
"""Translate completed sample report CSVs at the export and import boundaries.

All cells are strings. Keep this module self-contained for standalone CSV import
and QC installations that do not have Nextflow, pandas or a pipeline checkout.
"""

import argparse
import csv
import re
from pathlib import Path


# These names have the same meaning across the sequencing report formats.
COMMON = {
    "SampleID": "fasta_sample_uid",
    "OriginalName": "fasta_sample_name",
    "RunID": "run_id",
    "Instrument ID": "sequencing_instrument_id",
    "Date": "report_generated_date",
    "Release Version": "method_release_label",
    # Sample-sheet fields
    "Barcode": "barcode_id",
    "Pool": "sequencing_pool_id",
    "PCR-PlatePosition": "pcr_plate_well",
    "KonsCt": "kons_ct",
    "fastq_1": "fastq_1_path",
    "fastq_2": "fastq_2_path",
}

FLUSEQ = {
    "Subtype": "subtype_or_lineage_call",
    "Sekvens_Resultat": "reported_subtype_or_lineage",
    "Mutation reference": "comparison_reference_name",
    "Vaccine mutation reference": "vaccine_reference_name",
    "NGS_QC_Sum": "segment_qc_flags",
    "GISAID_Comment": "gisaid_review_flag",
    # Run metrics
    "IRMA_initial": "irma_input_read_count",
    "IRMA_failQC": "irma_qc_failed_read_count",
    "IRMA_passQC": "irma_qc_passed_read_count",
    "IRMA_chimeric": "irma_chimeric_read_count",
    "IRMA_nomatch": "irma_unmatched_read_count",
    "IRMA_match": "irma_matched_read_count",
    "IRMA_altmatch": "irma_alternate_match_read_count",
    "IRMA_noise": "irma_alternate_to_matched_read_ratio",
    "Internal_Barcode_Mode": "internal_barcode_mode",
    "Internal_Barcode_Assigned": "internal_barcode_assigned_id",
    "Internal_Barcode_Total_Reads": "internal_barcode_input_read_count",
    "Internal_Barcode_Eligible_Reads": "internal_barcode_eligible_read_count",
    "Internal_Barcode_Exact_Core_Reads": "internal_barcode_exact_core_read_count",
    "Internal_Barcode_Different_Core_Reads": "internal_barcode_other_barcode_read_count",
    "Internal_Barcode_Flank_Supported_Reads": "internal_barcode_flank_supported_read_count",
    "Internal_Barcode_Removed_Reads": "internal_barcode_removed_read_count",
    # Summary fields
    "clade": "clade_unspecified_segment",
    "legacy-clade": "nextclade_ha_legacy_clade",
    "subclade": "nextclade_ha_subclade",
    "clade NA": "nextclade_na_clade",
    "glycosylation": "nextclade_ha_glycosylation_motifs",
    # Reporting codes
    "DR_Res_Adamantine": "antiviral_adamantane_reporting_code",
    "DR_Res_Oseltamivir": "antiviral_oseltamivir_reporting_code",
    "DR_Res_Zanamivir": "antiviral_zanamivir_reporting_code",
    "DR_Res_Peramivir": "antiviral_peramivir_reporting_code",
    "DR_Res_Laninamivir": "antiviral_laninamivir_reporting_code",
    "DR_Res_Baloxavir": "antiviral_baloxavir_reporting_code",
    "DR_M2_Mut": "antiviral_m2_reported_mutations",
    "DR_NA_Mut": "antiviral_na_reported_mutations",
    "DR_PA_Mut": "antiviral_pa_reported_mutations",
    # Avian annotations
    " Genotype": "blast_genotype",
    "Genotype_Genin2": "genin2_genotype",
    "Reassortment_Status": "reassortment_screen_status",
    "Reassortment_Reasons": "reassortment_screen_reasons",
    "Reassortment_Origins": "reassortment_reference_origins",
    "Reassortment_Subtypes": "reassortment_reference_subtypes",
    "Reassortment_ReferenceStrains": "reassortment_reference_strains",
    # Human annotations
    "Subclade_Nomenclature_Profile": "ha_rules_profile",
    "Subclade_Nomenclature_Source": "ha_rules_source",
    "Subclade_Nomenclature_Clade": "ha_rules_assigned_clade",
    "Subclade_Nomenclature_Clade_Long": "ha_rules_assigned_clade_long_name",
    "Subclade_Nomenclature_Subclade": "ha_rules_assigned_subclade",
    "Subclade_Nomenclature_Lineage_Path": "ha_rules_lineage_path",
    "Subclade_Nomenclature_Key_Mutations": "ha_rules_subclade_matched_mutations",
    "Subclade_Nomenclature_Lineage_Key_Mutations": "ha_rules_lineage_matched_mutations",
    "Subclade_Nomenclature_Clade_Key_Mutations": "ha_rules_clade_matched_mutations",
    "Subclade_Nomenclature_Lineage_Additive_Mutations": "ha_rules_lineage_mutations_by_ancestor",
    "Subclade_Nomenclature_Subclade_Match_Fraction": "ha_rules_assigned_subclade_match_fraction",
    "Subclade_Nomenclature_Subclade_Missing_Mutations": "ha_rules_assigned_subclade_unmatched_mutations",
    "Subclade_Nomenclature_Closest_Subclade": "ha_rules_closest_subclade",
    "Subclade_Nomenclature_Closest_Subclade_Match_Fraction": "ha_rules_closest_subclade_match_fraction",
    "Subclade_Nomenclature_Closest_Subclade_Missing_Mutations": "ha_rules_closest_subclade_unmatched_mutations",
    "Subclade_Nomenclature_Clade_Match_Fraction": "ha_rules_assigned_clade_match_fraction",
    "Subclade_Nomenclature_Unique_Mutations": "ha_rules_mutations_outside_lineage_rules",
    "Characterisation_Profile": "characterisation_profile",
    "Characterisation_Status": "characterisation_status",
    "Characterisation_Reference_Virus": "characterisation_reporting_reference_virus",
    "Characterisation_Reference_Role": "characterisation_reporting_reference_role",
    "Characterisation_Reporting_Category_Subclade": "characterisation_reporting_subclade",
    "Characterisation_Closest_Guideline_Reference": "characterisation_closest_guideline_reference",
    "Characterisation_Closest_Guideline_Subclade": "characterisation_closest_guideline_subclade",
    "Characterisation_Guideline_Extra_Mutations": "characterisation_guideline_extra_mutations",
    "Characterisation_Sample_Extra_Mutations": "characterisation_sample_extra_aa_changes",
    "Characterisation_All_Extra_Mutations": "characterisation_combined_extra_mutations",
    "Characterisation_Result": "characterisation_display_result",
    "Characterisation_Subclade_Match_Fraction": "characterisation_subclade_match_fraction",
    "Characterisation_Missing_Subclade_Mutations": "characterisation_unmatched_subclade_mutations",
    "Characterisation_Guideline_Source": "characterisation_guideline_filename",
    "Differences": "unqualified_aa_substitutions",
}

SEGMENTS = ("HA", "NA", "MP", "NP", "NS", "PA", "PB1", "PB2")
# The second column is the spelling in the avian FASTQ report.
SEGMENT_FIELDS = (
    ("Nextclade QC", "qc.overallStatus", "qc_status"),
    ("Nextclade Mixed Sites", None, "mixed_site_count"),
    ("frameShifts", "frameShifts", "frameshifts"),
    ("aaDeletions", "aaDeletions", "aa_deletions"),
    ("aaInsertions", "aaInsertions", "aa_insertions"),
    (None, "coverage", "coverage_fraction"),
    (None, "totalNonACGTNs", "ambiguous_non_n_base_count"),
    (None, "aaSubstitutions", "aa_substitutions"),
)
REFERENCE_NAMES = {
    "human": "human",
    "human_vaccine": "vaccine",
    "inhibition_human": "human_antiviral",
    "inhibition": "antiviral",
    "mamailian": "mammalian",
}
# Only these two sets of labels carry duplicate whole-segment values.
# Product-specific fields such as "M1 Differences human" remain distinct.
PAIRED = {"HA": ("HA1", "HA2"), "MP": ("M1", "M2")}
PARTS = (
    (re.compile(r"(.+ Differences mamailian)_[1-3]"), None),
    (re.compile(r"(NC_\w+_aaSubstitutions)_[1-4]"), None),
    (re.compile(r"HA_glycosylation_[1-3]"), "glycosylation"),
)


def mapping(workflow, avian_fastq=False):
    """Build the fixed names for one input format, in legacy -> v2 order."""
    names = {**COMMON, **FLUSEQ}
    names["Sample"] = "sample_id" if workflow == "fastq" else "source_sample_key"
    names["Coverage-M"] = "consensus_mp_non_n_pct"
    for segment in SEGMENTS:
        key = segment.lower()
        names[f"Coverage-{segment}"] = f"consensus_{key}_non_n_pct"
        names[f"DEPTH_{segment}"] = f"irma_{key}_read_count"
        names[f"Reassortment_{segment}"] = f"reassortment_{key}_reference_hit"
        for prefix, avian, suffix in SEGMENT_FIELDS:
            field = f"nextclade_{key}_{suffix}"
            if avian_fastq and avian:
                names[f"NC_{segment}_{avian}"] = field
            elif not avian_fastq and prefix:
                for product in PAIRED.get(segment, (segment,)):
                    names[f"{prefix} {product}"] = field
    return names


# Optional, input-defined products use the same templates in both directions.
TEMPLATES = [
    ("Coverage-{}", "consensus_{}_non_n_pct"),
    ("DEPTH_{}", "irma_{}_read_count"),
    ("{} inhibtion mutations", "antiviral_{}_lookup_matches"),
    ("{} mammalian mutations", "mammalian_lookup_{}_matches"),
    ("Flumut_{}", "flumut_{}_markers"),
    ("Effect_{}", "flumut_{}_effect_annotations"),
]
for legacy, standard in REFERENCE_NAMES.items():
    TEMPLATES.extend(
        [
            ("{} Differences " + legacy, standard + "_ref_{}_aa_substitutions"),
            ("{} " + legacy + " full amino acid list", standard + "_ref_{}_aa_by_position"),
        ]
    )


def dynamic_name(name, reverse=False):
    for old, new in TEMPLATES:
        source, target = (new, old) if reverse else (old, new)
        prefix, suffix = source.split("{}")
        if not name.startswith(prefix) or not name.endswith(suffix):
            continue
        product = name[len(prefix) : len(name) - len(suffix)]
        if not re.fullmatch("[A-Za-z0-9_]+", product):
            continue
        if reverse:
            label = product.upper()
            if product == "signal_peptide":
                label = "SigPep" if " human" in old else "SIG"
            elif product == "unknown":
                label = "Unknown"
        else:
            label = "signal_peptide" if product in ("SIG", "SigPep") else product.lower()
        return target.format(label)
    return name


def check_headers(fields):
    cleaned = [name.strip().casefold() for name in fields]
    if not cleaned or "" in cleaned or len(set(cleaned)) != len(cleaned):
        raise ValueError("Missing, empty or duplicate report column names")


def display_source(name):
    for pattern, source in PARTS:
        match = pattern.fullmatch(name)
        if match:
            return source or match[1]
    return None


def check_display_parts(row, parts, number):
    """Never discard an entry that only exists in a display column."""
    for parent, columns in parts.items():
        complete = [s.strip() for s in row[parent].split(";") if s.strip()]
        start = 0
        for column in columns:
            value = row[column].strip()
            if value in ("", "NA", "No mutation", "No mutations", "No glycosylation"):
                continue
            for item in value.split(";"):
                if item.strip():
                    try:
                        start = complete.index(item.strip(), start) + 1
                    except ValueError:
                        raise ValueError(f"{column} disagrees with {parent} at row {number}") from None


def export_table(table, mode):
    """Collapse only known aliases and display parts. Preserve extra site fields."""
    fields, rows = table
    check_headers(fields)
    names = mapping(mode.split("-")[-1], mode == "avian-fastq")
    groups = {}
    parts = {}
    for name in fields:
        parent = display_source(name)
        if parent:
            if parent not in fields:
                raise ValueError(f"Cannot remove {name} without its complete column {parent}")
            parts.setdefault(parent, []).append(name)
            continue
        target = names[name] if name in names else dynamic_name(name)
        if target in groups and (name not in names or groups[target][0] not in names):
            raise ValueError(f"Report columns collide at {target}")
        groups.setdefault(target, []).append(name)
    check_headers(groups)
    for columns in parts.values():
        columns.sort()

    converted = []
    for number, row in enumerate(rows, 2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Wrong number of cells at report row {number}")
        check_display_parts(row, parts, number)
        result = {}
        for target, sources in groups.items():
            value = row[sources[0]]
            for name in sources[1:]:
                other = row[name]
                if other.strip() and value.strip() and other != value:
                    raise ValueError(f"Conflicting columns for {target} at row {number}")
                if other.strip():
                    value = other
            result[target] = value
        converted.append(result)
    return list(groups), converted


def glycosylation_parts(value):
    # The original import XML binds part two to NC_HA_Gly_2. The other
    # parts are also retained in existing masters as unmapped columns.
    if value in ("", "NA", "No glycosylation"):
        return [value] * 3
    items = [item.strip() for item in value.split(";") if item.strip()]
    return [";".join(group) or "NA" for group in (items[:22], items[22:44], items[44:])]


def mammalian_parts(value):
    # Match the three legacy display fields for avian master updates only.
    chunks = ["", "", ""]
    i = 0
    for item in value.split(";"):
        if item.strip():
            piece = item.strip() + ";"
            if i < 2 and chunks[i] and len(chunks[i]) + len(piece) > 140:
                i += 1
            chunks[i] += piece
    return chunks


def legacy_table(table, workflow):
    """Read either report version through the existing XML and QC contracts."""
    fields, rows = table
    identity = "sample_id" if workflow == "fastq" else "fasta_sample_name"
    if identity not in fields:
        return table
    reverse = {}
    matrix_alias = "Coverage-M" if workflow == "fastq" else "Coverage-MP"
    for old, new in mapping(workflow).items():
        if old != matrix_alias:
            reverse.setdefault(new, []).append(old)
    targets = {}
    split = {}
    for name in fields:
        if name in reverse:
            targets[name] = reverse[name]
        else:
            targets[name] = [dynamic_name(name, reverse=True)]
        old = targets[name][0]
        if old == "glycosylation":
            split["HA_glycosylation"] = (old, glycosylation_parts)
        elif old.endswith(" Differences mamailian"):
            split[old] = (old, mammalian_parts)
    headers = [column for group in targets.values() for column in group]
    headers.extend(f"{label}_{i}" for label in split for i in range(1, 4))
    check_headers(headers)
    converted = []
    for row in rows:
        result = {column: row[name] for name, group in targets.items() for column in group}
        for label, (old, splitter) in split.items():
            for i, part in enumerate(splitter(result[old]), 1):
                result[f"{label}_{i}"] = part
        converted.append(result)
    return headers, converted


def main():
    parser = argparse.ArgumentParser(description="Export a completed flu-seq sample CSV with v2 headers.")
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--mode", required=True, choices=("human-fastq", "human-fasta", "avian-fastq", "avian-fasta"))
    args = parser.parse_args()
    try:
        with args.source.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, strict=True)
            fields, rows = export_table((reader.fieldnames or [], reader), args.mode)
        with args.output.open("x", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    except (OSError, ValueError, csv.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
