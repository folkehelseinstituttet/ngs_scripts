# Local avian influenza trees

Both wrappers build separate H5N1 and H5N5 Auspice datasets. The HA wrapper
uses the HA segment. The whole-genome wrapper builds one tree per subtype from
all eight aligned segments. Both use the local HA configuration for subtype,
date (2024 onward), host and clade exclusions, sampling, tree inference, time
refinement, geographic traits and export.

## Run a build

For a whole-genome build, place `AINF.csv` and `AINF.fasta` together in a local
folder such as `~/avian_inputs/`. One FASTA can contain all segments from all
strains. From `nextstrain/influenza` in the scripts checkout, run:

```bash
bash wrapper_avian_full_genome.sh ~/avian_inputs/AINF.csv ~/avian_inputs/AINF.fasta
```

In a combined FASTA, `>A/chicken/USA/258beb87/2024|02-NA` assigns the sequence
to NA for metadata strain `A/chicken/USA/258beb87/2024`. The parser reads the
segment name after the numeric prefix and accepts unnumbered names such as
`|PB2` as well. It maps `03-M` to MP and skips translated protein records marked
`_TRANSL`. Records can appear in any order. Whitespace in a strain name matches
underscores in the prepared metadata.

Both wrappers replace apostrophes and backslashes with underscores in the
prepared FASTA identifiers and metadata `strain` column so Augur can write the
Newick tree. Preparation prints each rename and stops if two distinct metadata
IDs would produce the same tree tip. Supply the original input files when
rerunning a build that failed with an invalid Newick strain name.

You can also pass a directory in place of the combined FASTA. It must contain
`sequences_pb2.fasta`, `sequences_pb1.fasta`,
`sequences_pa.fasta`, `sequences_ha.fasta`, `sequences_np.fasta`,
`sequences_na.fasta`, `sequences_mp.fasta` and `sequences_ns.fasta`. Each
FASTA identifier must match a metadata `strain`. For an HA-only build, use
`bash wrapper_avian_ha.sh data/metadata.tsv data/sequences_ha.fasta`.

### Metadata CSV

Use either the raw AINF export or a UTF-8 comma-separated file with one row per
strain. A prepared CSV has seven required columns. For example:

```csv
strain,date,region,country,division,host,subtype
A/chicken/USA/258beb87/2024,2024-03-15,North America,USA,unknown,chicken,H5N1
```

`strain` is the FASTA identifier before the pipe. `date` is the collection date
in year-month-day order. `region` is the continent and `division` is the state,
province or county. Use `unknown` for a missing division. Both H5N1 and H5N5
need eligible strains from 2024 onward with a known host and all eight segments.
Prepared TSVs use the same column names.

The wrapper reads a raw `AINF.csv` directly and picks the first populated field
for each row where alternatives are listed:

| Meaning | Raw export column |
| --- | --- |
| Strain | `KEY` |
| Collection date | `Collection_Date` or `PROVE_TATT` |
| Subtype | `Subtype` or `NGS_SEKVENS_RESULTAT` |
| Host | `GISAID_HOST` |
| Geography | `GISAID_LOCATION` or `PASIENT_FYLKE_NAME`, e.g. `Europe / Norway / Vestland` |

The whole-genome wrapper also accepts a legacy GISAID Excel metadata export.
Excel conversion needs pandas and the corresponding Excel reader (xlrd for XLS,
openpyxl for XLSX) in the calling Python environment.

```bash
bash wrapper_avian_full_genome.sh --prepare-only metadata.xls sequences.fasta
bash wrapper_avian_full_genome.sh --dry-run data/metadata.tsv data/
```

### Running from the N-drive

Put both files in
`\\pos1-fhi-svm01.fhi.no\styrt\Virologi\NGS\tmp\avianflu_nextstrain`.
On the Linux analysis machine, run the following from `nextstrain/influenza`:

```bash
SMB_METADATA=AINF.csv SMB_GENOME_FASTA=AINF.fasta bash wrapper_avian_full_genome.sh
```

Without these filename overrides, SMB mode downloads `metadata.tsv` and the
individual segment FASTAs. Override `SMB_HOST`, `SMB_SOURCE` or `SMB_AUTH`
(default `~/.smbcreds`) to change
the source or credentials. Add `--upload` to copy the two completed JSONs to a
new run folder under `SMB_PARENT`.

## How the whole-genome tree is built

Preparation counts segments for each strain directly from the supplied FASTAs.
Each segment must contain valid nucleotide characters and pass its minimum
unambiguous-base count. In PB2, PB1, PA, HA, NP, NA, MP and NS order, the
minimums are 2100, 2100, 2000, 1600, 1400, 1270, 900 and 800. Both subtypes
must have complete records from 2024 onward.

The upstream HA filter selects the strain set once per subtype, with the
additional requirement that all eight segments passed preparation. The same
strain IDs are then used for every segment. MAFFT aligns each segment to its
reference. The workflow joins those alignments by strain in the order above and
uses the result for IQ-TREE and Augur refinement. The genome clock rate is the
average of the eight segment rates weighted by reference length.

H5N5 uses the upstream H5Nx resources and a bundled N5 neuraminidase reference.
The genome annotations use the same references and segment offsets as the
alignments. [N5 reference record KX458006.1](https://www.ncbi.nlm.nih.gov/nuccore/KX458006.1)

## Environment and results

`PROJECT_DIR` defaults to `~/avian_project`. Both wrappers use the upstream
checkout at `$PROJECT_DIR/avian-flu`, or the path in `AVIAN_REPO`. They clone a
missing checkout and record the Git revision in the run directory. Each run
uses a fresh copy of the workflow resources.

The default Conda environment is `AVIAN_HA`. The tested checkout requires
Snakemake 8 or newer, Augur 34.1.2 or newer, MAFFT and IQ-TREE. To use the
active environment, set `CONDA_ENV=''`. On a machine with the existing
`SNAKEMAKE` environment, the HA and genome wrappers can share this setup.

```bash
conda create --name AVIAN_HA --clone SNAKEMAKE --yes
conda run --name AVIAN_HA python -m pip install 'nextstrain-augur==34.1.2'
```

`--prepare-only` with CSV or TSV inputs requires only Python's standard library.
`--dry-run` also checks the Snakemake job graph. Set `CORES` to limit parallelism.

Runs are saved under `~/avianflu_ha_runs` or `~/avianflu_genome_runs`, or under
`RUN_ROOT` when set. Within a genome run, the two JSONs are
`auspice/avian-flu_h5n1_genome_local.json` and
`auspice/avian-flu_h5n5_genome_local.json`. The concatenated alignment, matching
metadata and dated Newick tree are under `results/<subtype>/genome/local/`.
The HA run writes `auspice/avian-flu_h5n1_ha_local.json` and
`auspice/avian-flu_h5n5_ha_local.json`.
