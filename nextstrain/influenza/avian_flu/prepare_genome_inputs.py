#!/usr/bin/env python3
"""Prepare the eight segment FASTAs and metadata used for genome cohort selection."""

import argparse
import re
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from avian_metadata import check_subtypes, read_metadata, tree_strain_name, write_metadata

# Minimum unambiguous bases from the segment-specific genome build filters.
MIN_LENGTH = dict(pb2=2100, pb1=2100, pa=2000, ha=1600, np=1400, na=1270, mp=900, ns=800)
INVALID_BASE = re.compile("[^ACGTRYSWKMBDHVN?-]")


def fasta_records(path):
    with path.open() as handle:
        header = None
        chunks = []
        for line in handle:
            line = line.strip()
            if line.startswith(">"):
                if header is not None:
                    yield header, "".join(chunks).upper()
                header = line[1:].strip()
                if not header:
                    raise ValueError(f"Empty FASTA header in {path}")
                chunks = []
            elif line:
                if header is None:
                    raise ValueError(f"Sequence before the first FASTA header in {path}")
                chunks.append(line)
        if header is not None:
            yield header, "".join(chunks).upper()


def combined_id(header):
    if "|" in header:
        strain, segment, *_ = header.split("|")
        segment = re.split(r"\s", segment.strip(), maxsplit=1)[0]
    elif match := re.fullmatch(r"(\S+)\s+.*?segment[:=]\s*(\w+).*", header, re.I):
        strain, segment = match.groups()
    elif "_" in header:
        strain, segment = header.rsplit("_", 1)
    else:
        raise ValueError(f"Expected a strain|segment FASTA header, got {header!r}")
    # The export's numeric prefix is a display order. The name identifies the segment.
    segment = re.sub(r"^[0-9]{2}-", "", segment.strip().lower())
    if segment.endswith("_transl"):
        return strain.strip(), None
    if segment == "m":
        segment = "mp"
    if segment not in MIN_LENGTH:
        raise ValueError(f"Unknown segment in FASTA header {header!r}")
    return strain.strip(), segment


def prepare(metadata, source, output):
    columns, rows = read_metadata(metadata)
    known = {row["strain"] for row in rows}
    sources = {seg: source / f"sequences_{seg}.fasta" for seg in MIN_LENGTH} if source.is_dir() else {None: source}
    for path in sources.values():
        if not path.is_file():
            raise ValueError(f"Missing segment FASTA: {path}")

    seen = {seg: set() for seg in MIN_LENGTH}
    source_ids = {}
    translations = 0
    passing = Counter()
    rejected = Counter()
    # A fresh destination also prevents overwriting input files or mixing runs.
    output.mkdir(parents=True, exist_ok=False)
    with ExitStack() as stack:
        files = {seg: stack.enter_context((output / f"sequences_{seg}.fasta").open("w")) for seg in MIN_LENGTH}
        for file_segment, path in sources.items():
            for header, sequence in fasta_records(path):
                if file_segment is None:
                    source_id, segment = combined_id(header)
                    if segment is None:
                        translations += 1
                        continue
                    # The prepared GISAID metadata represents runs of whitespace as underscores.
                    strain = "_".join(source_id.split())
                    if source_ids.setdefault(strain, source_id) != source_id:
                        raise ValueError(f"Distinct FASTA strain names resolve to {strain!r}")
                else:
                    strain, segment = header.split()[0], file_segment
                if strain not in known:
                    raise ValueError(f"{segment.upper()} FASTA identifier lacks metadata: {strain}")
                if strain in seen[segment]:
                    raise ValueError(f"Duplicate {segment.upper()} FASTA record for {strain}")
                seen[segment].add(strain)
                if INVALID_BASE.search(sequence) or sum(sequence.count(base) for base in "ACGT") < MIN_LENGTH[segment]:
                    rejected[segment] += 1
                    continue
                files[segment].write(f">{tree_strain_name(strain)}\n{sequence}\n")
                passing[strain] += 1

    if translations:
        print(f"Skipped {translations} translated protein records (_TRANSL)")
    for seg, ids in seen.items():
        if not ids:
            raise ValueError(f"No {seg.upper()} FASTA records")
        print(f"{seg.upper()}: {len(ids)} records, {rejected[seg]} failed sequence filters")
    complete = {strain for strain, count in passing.items() if count == len(MIN_LENGTH)}
    print(f"{len(complete)} of {len(known)} metadata strains have all eight qualifying segments")
    for summary in check_subtypes(rows, complete, "whole-genome"):
        print(summary)
    # Upstream samples HA once from n_segments=8, then selects those exact IDs
    # in every other segment. Derive the count from the files that will be used.
    if "n_segments" not in columns:
        columns.append("n_segments")
    for row in rows:
        row["n_segments"] = passing[row["strain"]]
    write_metadata(output / "metadata.tsv", columns, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", type=Path)
    parser.add_argument("sequences", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        prepare(args.metadata, args.sequences, args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Input error: {error}\n")
