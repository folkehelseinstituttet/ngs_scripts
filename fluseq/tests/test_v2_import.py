"""Operational report import checks with synthetic tables and local paths."""

import importlib
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "master_csv/bin"


@pytest.mark.parametrize("mode", ["human-fastq", "human-fasta", "avian-fasta"])
def test_import_and_retry_across_versions(tmp_path, monkeypatch, mode):
    monkeypatch.syspath_prepend(str(BIN))
    merge = importlib.import_module("merge_master_csv")
    qc = importlib.import_module("report_qc_html")
    diagnostics = importlib.import_module("diagnose_master_ids")
    workflow = mode.split("-")[1]
    master = tmp_path / "master.csv"
    metadata = tmp_path / "metadata.csv"
    legacy = tmp_path / "legacy.csv"
    v2 = tmp_path / "current.csv"
    master.write_text("Prove_LW_ID;NGS_LW_ID;Keep\n00001;00068;yes\n")
    metadata.write_text("Prove_LW_ID;NGS_LW_ID;RekvNr\n00001;00068;00033\n")
    if workflow == "fastq":
        ids, values = "Sample", "00068"
    else:
        ids, values = "SampleID,OriginalName,Sample", "UID1,00068,extra-key"
    if mode == "avian-fasta":
        ids += ",M Differences mamailian,M Differences mamailian_1,M Differences mamailian_2,M Differences mamailian_3"
        values += ",text,text;,,"
    legacy.write_text(f"{ids},RunID,Coverage-M,Site field\n{values},0002,0,NA\n")
    subprocess.run([sys.executable, BIN / "report_schema.py", legacy, v2, "--mode", mode], check=True)
    env = dict(os.environ)
    prefix = "AVIANSEQ" if mode == "avian-fasta" else "FLUSEQ"
    env.update({prefix + "_MASTER_UPDATE": "true", prefix + "_MASTER_CSV": str(master),
                prefix + "_METADATA_CSV": str(metadata)})
    command = [sys.executable, BIN / "update_master_csv.py", "--profile", mode.split("-")[0],
               "--workflow", workflow, "--report"]
    before = master.read_bytes()
    subprocess.run([*command, v2], env=env, check=True)
    after = master.read_bytes()
    assert before != after
    headings, (row,) = merge.read_table(master)
    assert row["Prove_LW_ID"] == "00001" and row["NGS_LW_ID"] == "00068" and row["Keep"] == "yes"
    assert row["NGS_Run_ID"] == "0002" and row["NGS_Coverage_M"] == "0" and row["Site field"] == "NA"
    assert not set(headings).intersection({"run_id", "sample_id", "fasta_sample_name", "fasta_sample_uid"})
    if workflow == "fasta":
        assert row["OriginalName"] == "00068" and row["SampleID"] == "UID1"
    if mode == "avian-fasta":
        assert row["M Differences mamailian_1"] == "text;"
    for path in (legacy, v2):
        subprocess.run([*command, path], env=env, check=True)
        assert master.read_bytes() == after
    assert len(list(tmp_path.glob("master.csv.bak.*"))) == 1
    assert qc.build_report(legacy, [row], workflow)["samples"] == qc.build_report(v2, [row], workflow)["samples"]
    metadata.write_text("Prove_LW_ID;NGS_LW_ID\n00002;00068\n")
    conflicts = diagnostics.find_conflicts(merge.read_table(master), merge.read_table(metadata), merge.read_table(v2),
                                           workflow)
    assert conflicts and all(record["in_current_report"] == "yes" for record in conflicts)


@pytest.fixture(params=sorted(ROOT.glob("*wrapper.sh")), ids=lambda path: path.stem)
def schema_wrapper(request, tmp_path):
    """Run the real option parser up to the work directory check, then capture just the CSV arguments."""
    wrapper = request.param
    source = wrapper.read_text()
    prefix = source[:source.index('if [ -e "$HOME/$RUN" ]')]
    argument, = [line.strip() for line in source.splitlines() if '"${report_schema_args[@]}"' in line]
    script = tmp_path / "fluseq" / wrapper.name
    script.parent.mkdir()
    script.write_text(prefix + "printf 'arg=%s\\n' " + argument + "\n  end\n")
    logging = tmp_path / "resp-virus-toolkit/wrapper_logging.sh"
    logging.parent.mkdir()
    logging.write_text("wrapper_logs_init() { :; }\n")
    variable = "AVIANSEQ_REPORT_SCHEMA" if wrapper.name.startswith("avian") else "FLUSEQ_REPORT_SCHEMA"

    def run(*options, inherited=None):
        env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}
        if inherited is not None:
            env[variable] = inherited
        return subprocess.run(["bash", str(script), "-r", "DEMO", "-y", "2026", "-s", "SesTEST", *options],
                              env=env, capture_output=True, text=True, timeout=10)

    return run


@pytest.mark.parametrize("inherited,options,expected", [
    (None, [], None),
    ("", [], None),
    ("v2", [], "v2"),
    ("both", [], "both"),
    ("v2", ["-S", "legacy"], "legacy"),
    ("legacy", ["-S", "both"], "both"),
    ("both", ["-S", "v2"], "v2"),
    ("invalid", ["-S", "both"], "both"),
    (None, ["-Sv2"], "v2"),
])
def test_optional_report_schema_argument(schema_wrapper, inherited, options, expected):
    result = schema_wrapper(*options, inherited=inherited)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"Report schema: {expected or 'legacy'}" in result.stdout.splitlines()
    arguments = [line[4:] for line in result.stdout.splitlines() if line.startswith("arg=")]
    assert arguments == (["--report_schema", expected, "end"] if expected else ["end"])


@pytest.mark.parametrize("inherited,options", [
    ("unknown", []),
    ("both", ["-S", ""]),
    ("legacy", ["-S", "unknown"]),
    ("v2", ["-S"]),
])
def test_invalid_schema_stops_before_setup(schema_wrapper, inherited, options):
    result = schema_wrapper(*options, inherited=inherited)
    assert result.returncode != 0
    assert "-S" in result.stdout + result.stderr
    assert "arg=" not in result.stdout


def test_report_schema_help(schema_wrapper):
    result = schema_wrapper("-h")
    assert result.returncode == 0
    line = next(line for line in result.stdout.splitlines() if "-S SCHEMA" in line)
    assert all(word in line for word in ("legacy", "both", "v2", "REPORT_SCHEMA"))
