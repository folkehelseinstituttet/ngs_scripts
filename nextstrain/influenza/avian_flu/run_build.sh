#!/usr/bin/env bash
# Shared launcher for the local HA and concatenated whole-genome workflows.
set -Eeuo pipefail

FOCUS="$1"
shift
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${PROJECT_DIR:-$HOME/avian_project}"
AVIAN_REPO="${AVIAN_REPO:-$PROJECT_DIR/avian-flu}"
RUN_ROOT="${RUN_ROOT:-$HOME/avianflu_${FOCUS}_runs}"
CONDA_ENV="${CONDA_ENV-AVIAN_HA}"
CORES="${CORES:-$(nproc)}"
SMB_HOST="${SMB_HOST:-//pos1-fhi-svm01.fhi.no/styrt}"
SMB_AUTH="${SMB_AUTH:-$HOME/.smbcreds}"
SMB_SOURCE="${SMB_SOURCE:-Virologi/NGS/tmp/avianflu_nextstrain}"
SMB_PARENT="${SMB_PARENT:-Virologi/NGS/1-NGS-Analyser/1-Rutine/2-Resultater/Influensa/11-Nextstrain}"
MODE=build
USE_SMB=false
UPLOAD=false
INPUTS=()

usage() {
    if [[ "$FOCUS" == ha ]]; then
        echo "Usage: wrapper_avian_ha.sh [options] [metadata.csv sequences_ha.fasta]"
    else
        echo "Usage: wrapper_avian_full_genome.sh [options] [metadata.csv sequences.fasta]"
        echo "Metadata can be a prepared CSV/TSV or a raw AINF.csv export."
        echo "Combined FASTA example: >A/chicken/USA/258beb87/2024|02-NA"
        echo "A segment directory and legacy metadata.xls[x] are also supported."
        echo "For a combined FASTA on the share, set SMB_GENOME_FASTA to its filename."
    fi
    cat <<'EOF'
With no paths, download SMB_METADATA (default metadata.tsv) and the FASTA inputs from SMB_SOURCE.
Build separate H5N1 and H5N5 trees from 2024 onward.
The genome build requires pb2, pb1, pa, ha, np, na, mp and ns for each strain.

  --prepare-only  Validate and prepare inputs without needing Nextstrain
  --dry-run       Prepare a separate run and check the Snakemake job graph
  --smb           Explicitly select the default SMB download mode
  --upload        Upload both completed JSON files to a new SMB run folder
  -h, --help      Show this help

Environment: PROJECT_DIR, AVIAN_REPO, RUN_ROOT, CONDA_ENV, CONDA_SH, CORES,
             SMB_HOST, SMB_AUTH, SMB_SOURCE, SMB_PARENT, SMB_METADATA.
Set CONDA_ENV='' to use tools already on PATH.
Each invocation creates a new directory under RUN_ROOT.
PROJECT_DIR defaults to ~/avian_project; AVIAN_REPO to PROJECT_DIR/avian-flu.
A missing avian-flu checkout is cloned; existing checkouts are never updated.
Source input files are never modified.
EOF
}
die() { echo "Error: $*" >&2; exit 1; }
require() { command -v "$1" >/dev/null || die "Required command not found: $1"; }

while (($#)); do
    case "$1" in
        --prepare-only) MODE=prepare ;;
        --dry-run) MODE=dry-run ;;
        --smb) USE_SMB=true ;;
        --upload) UPLOAD=true ;;
        -h|--help) usage; exit 0 ;;
        --*) die "Unknown option: $1" ;;
        *) INPUTS+=("$1") ;;
    esac
    shift
done
[[ ${#INPUTS[@]} == 0 || ${#INPUTS[@]} == 2 ]] || die "Supply metadata and sequence inputs together (see --help)."
if $USE_SMB && ((${#INPUTS[@]})); then die "Use either local paths or --smb."; fi
if ((${#INPUTS[@]} == 0)); then USE_SMB=true; fi
[[ "$CORES" =~ ^[1-9][0-9]*$ ]] || die "CORES must be a positive integer."
require python3

mkdir -p "$RUN_ROOT"
RUN_ROOT="$(cd -- "$RUN_ROOT" && pwd)"
RUN_DIR="$(mktemp -d "$RUN_ROOT/$(date +%F_%H%M%S)_XXXXXX")"
echo "Run directory: $RUN_DIR"
trap 'echo "Run failed; files and logs are retained in $RUN_DIR" >&2' ERR

if $USE_SMB; then
    require smbclient
    [[ -r "$SMB_AUTH" ]] || die "Cannot read SMB credentials: $SMB_AUTH"
    mkdir "$RUN_DIR/downloads"
    SMB_METADATA="${SMB_METADATA:-metadata.tsv}"
    META="$RUN_DIR/downloads/$SMB_METADATA"
    FASTA="$RUN_DIR/downloads"
    files=("$SMB_METADATA")
    if [[ "$FOCUS" == ha ]]; then
        files+=(sequences_ha.fasta)
        FASTA="$FASTA/sequences_ha.fasta"
    elif [[ -n "${SMB_GENOME_FASTA:-}" ]]; then
        files+=("$SMB_GENOME_FASTA")
        FASTA="$FASTA/$SMB_GENOME_FASTA"
    else
        for segment in pb2 pb1 pa ha np na mp ns; do files+=("sequences_${segment}.fasta"); done
    fi
    (
        cd "$RUN_DIR/downloads"
        # Separate requests ensure failure of either download stops the run.
        for file in "${files[@]}"; do
            # Each basename is interpolated into an smbclient command.
            [[ "$file" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.\ -]*$ ]] ||
                die "Expected a filename in SMB_SOURCE (letters, digits, spaces, dots, hyphens, underscores)."
            smbclient "$SMB_HOST" -A "$SMB_AUTH" -D "$SMB_SOURCE" -c "get \"$file\""
        done
    )
else
    META="${INPUTS[0]}"
    FASTA="${INPUTS[1]}"
fi
[[ -s "$META" ]] || die "Metadata missing or empty: $META"
if [[ "$FOCUS" == genome && "${META,,}" =~ \.xlsx?$ ]]; then
    # Keep the legacy converter's intermediate files inside this run.
    mkdir "$RUN_DIR/excel"
    cp -- "$META" "$RUN_DIR/excel/input.${META##*.}"
    bash "$SCRIPT_DIR/convert_xls_to_tsv.sh" "$RUN_DIR/excel/input.${META##*.}"
    python3 "$SCRIPT_DIR/process_metadata.py" "$RUN_DIR/excel/input.tsv" "$RUN_DIR/excel/metadata.tsv"
    META="$RUN_DIR/excel/metadata.tsv"
fi
python3 "$SCRIPT_DIR/prepare_${FOCUS}_inputs.py" "$META" "$FASTA" "$RUN_DIR/local_data"
if [[ "$MODE" == prepare ]]; then
    echo "Inputs prepared: $RUN_DIR/local_data"
    exit 0
fi

if [[ -n "$CONDA_ENV" ]]; then
    CONDA_SH="${CONDA_SH:-$HOME/miniconda3/etc/profile.d/conda.sh}"
    [[ -f "$CONDA_SH" ]] || die "Cannot find $CONDA_SH; activate your environment and set CONDA_ENV=''."
    source "$CONDA_SH"
    conda activate "$CONDA_ENV"
fi
require snakemake
require augur
python3 - <<'PY'
from importlib.metadata import version
from packaging.version import Version
installed = version("nextstrain-augur")
if Version(installed) < Version("34.1.2"):
    raise SystemExit(f"Augur {installed} is too old; this workflow requires >=34.1.2. Select a compatible CONDA_ENV.")
PY
if [[ ! -e "$AVIAN_REPO" ]]; then
    require git
    mkdir -p "$(dirname "$AVIAN_REPO")"
    git clone --depth 1 --branch master https://github.com/nextstrain/avian-flu.git "$AVIAN_REPO"
fi
[[ -f "$AVIAN_REPO/rules/config.smk" ]] || die "Set AVIAN_REPO to a complete Nextstrain avian-flu checkout."

# Both builds run the same upstream rules in an isolated directory.
for directory in rules shared scripts config clade-labeling; do
    [[ -d "$AVIAN_REPO/$directory" ]] || die "Missing workflow directory: $AVIAN_REPO/$directory"
    cp -R "$AVIAN_REPO/$directory" "$RUN_DIR/"
done
if [[ -f "$AVIAN_REPO/nextstrain-pathogen.yaml" ]]; then
    cp "$AVIAN_REPO/nextstrain-pathogen.yaml" "$RUN_DIR/"
fi
cp -R "$SCRIPT_DIR/ha-focused" "$RUN_DIR/"
if [[ ! -f "$RUN_DIR/config/h5n1/color_ordering.tsv" ]]; then
    # Current upstream checkouts keep the segment build's ordering under shared/.
    cp "$RUN_DIR/config/shared/color_ordering_genoflu.tsv" "$RUN_DIR/config/h5n1/color_ordering.tsv"
fi
if [[ "$FOCUS" == genome ]]; then cp -R "$SCRIPT_DIR/genome-focused" "$RUN_DIR/"; fi
if command -v git >/dev/null && [[ -d "$AVIAN_REPO/.git" ]]; then
    git -C "$AVIAN_REPO" rev-parse HEAD > "$RUN_DIR/upstream-revision.txt"
fi
mkdir -p "$RUN_DIR/config/local-ha"
# An empty list prevents force-inclusion of unrelated reference strains.
: > "$RUN_DIR/config/local-ha/empty.txt"

TARGETS=("auspice/avian-flu_h5n1_${FOCUS}_local.json" "auspice/avian-flu_h5n5_${FOCUS}_local.json")
ARGS=(--cores "$CORES" -s "$FOCUS-focused/Snakefile" --printshellcmds --rerun-incomplete)
if [[ "$MODE" == dry-run ]]; then ARGS+=(--dry-run); fi
(
    cd "$RUN_DIR"
    snakemake "${ARGS[@]}" "${TARGETS[@]}" 2>&1 | tee snakemake.log
)
if [[ "$MODE" == dry-run ]]; then
    echo "Dry run passed. No tree was built or uploaded."
    exit 0
fi
for target in "${TARGETS[@]}"; do
    [[ -s "$RUN_DIR/$target" ]] || die "Build did not produce $target"
done

if $UPLOAD; then
    require smbclient
    SMB_LEAF="$(basename "$RUN_DIR")_Nextstrain_${FOCUS^^}"
    (
        cd "$RUN_DIR/auspice"
        smbclient "$SMB_HOST" -A "$SMB_AUTH" -D "$SMB_PARENT" \
            -c "mkdir $SMB_LEAF"
        for target in "${TARGETS[@]}"; do
            smbclient "$SMB_HOST" -A "$SMB_AUTH" -D "$SMB_PARENT/$SMB_LEAF" \
                -c "put $(basename "$target")"
        done
    )
fi
for target in "${TARGETS[@]}"; do
    echo "${FOCUS^^} build complete: $RUN_DIR/$target"
done
