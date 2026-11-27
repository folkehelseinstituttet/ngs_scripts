#!/usr/bin/env python3
"""Prepare existing metadata and HA FASTA without changing source files."""

import argparse
from collections import Counter
from pathlib import Path

from avian_metadata import check_subtypes, read_metadata, tree_strain_name, write_metadata


def prepare(metadata, fasta, output):
    columns, rows = read_metadata(metadata)
    strains = {row["strain"] for row in rows}
    fasta_ids = []
    with fasta.open() as handle:
        for line in handle:
            if line.startswith(">"):
                header = line[1:].strip()
                if not header:
                    raise ValueError("Empty FASTA header")
                fasta_ids.append(header.split()[0])
    if not fasta_ids:
        raise ValueError("No sequences in HA FASTA")
    if len(fasta_ids) != len(set(fasta_ids)):
        raise ValueError("Duplicate sequence identifiers in HA FASTA")
    unmatched = set(fasta_ids) - strains
    if unmatched:
        raise ValueError(f"{len(unmatched)} HA FASTA identifiers lack metadata; examples: {sorted(unmatched)[:3]}")

    summaries = check_subtypes(rows, set(fasta_ids), "HA")
    output.mkdir(parents=True, exist_ok=True)
    if metadata.resolve() == (output / "metadata.tsv").resolve() or fasta.resolve() == (output / "sequences_ha.fasta").resolve():
        raise ValueError("Output directory must differ from the source input directory")
    write_metadata(output / "metadata.tsv", columns, rows)
    with fasta.open(newline="") as source, (output / "sequences_ha.fasta").open("w", newline="") as dest:
        for line in source:
            if line.startswith(">"):
                strain = line[1:].split()[0]
                line = line.replace(strain, tree_strain_name(strain), 1)
            dest.write(line)
    print(f"Metadata: {len(rows)} unique strains; HA FASTA: {len(fasta_ids)} matching identifiers")
    print(f"Subtypes: {dict(Counter(row['virus_subtype'] for row in rows))}")
    for summary in summaries:
        print(summary)
    print("Existing geographic columns preserved; unknown values standardized to 'unknown'.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("fasta", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        prepare(args.metadata, args.fasta, args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Input error: {error}\n")


if __name__ == "__main__":
    main()
