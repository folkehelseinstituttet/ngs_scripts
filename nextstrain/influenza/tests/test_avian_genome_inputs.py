import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


WRAPPER = Path(__file__).resolve().parents[1] / "wrapper_avian_full_genome.sh"
SEGMENTS = ("pb2", "pb1", "pa", "ha", "np", "na", "mp", "ns")


class GenomeInputsTest(unittest.TestCase):
    def test_numbered_combined_fasta_matches_split_inputs(self):
        strain = r"A/ross's_goose/test/site\1/2024"
        tree_name = "A/ross_s_goose/test/site_1/2024"
        labels = {"na": "02-NA", "pb1": "04-PB1", "mp": "03-M", "ha": "01-HA",
                  "np": "06-NP", "pb2": "05-PB2", "ns": "08-NS", "pa": "07-PA"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / "metadata.tsv"
            metadata.write_text(
                "strain\tsubtype\tdate\tregion\tcountry\tdivision\thost\n"
                f"{strain}\tH5N1\t2024\tEurope\tNorway\t?\tavian\n"
                "second_bird\tH5N5\t2024\tEurope\tNorway\t?\tavian\n"
            )
            prepared_csv = root / "metadata.csv"
            prepared_csv.write_text(metadata.read_text().replace("\t", ","))
            split = root / "split"
            split.mkdir()
            combined = root / "all.fasta"
            with combined.open("w") as handle:
                for i, (segment, label) in enumerate(labels.items()):
                    seq = "ACGT" * 550 + "A" * i
                    print(f">{strain}|{label}\n{seq}\n>second bird|{label}\n{seq}T", file=handle)
                    (split / f"sequences_{segment}.fasta").write_text(
                        f">{strain}\n{seq}\n>second_bird\n{seq}T\n"
                    )
                print(f">{strain}|02-NA_TRANSL\nMKL", file=handle)

            runs = []
            for source, table in ((split, metadata), (combined, prepared_csv)):
                env = {**os.environ, "RUN_ROOT": str(root / f"run-{source.name}")}
                subprocess.run(["bash", str(WRAPPER), "--prepare-only", str(table), str(source)],
                               env=env, check=True, capture_output=True, text=True)
                runs.append(next(Path(env["RUN_ROOT"]).glob("*/local_data")))
            for name in ["metadata.tsv", *(f"sequences_{s}.fasta" for s in SEGMENTS)]:
                self.assertEqual((runs[0] / name).read_bytes(), (runs[1] / name).read_bytes(), name)
            for segment in SEGMENTS:
                headers = (runs[0] / f"sequences_{segment}.fasta").read_text().splitlines()[::2]
                self.assertEqual(headers, [f">{tree_name}", ">second_bird"])

            # HA-only input may have a description containing the same punctuation.
            ha_fasta = root / "ha.fasta"
            ha_fasta.write_text(f">{strain} {strain} description\nACGT\n>second_bird\nTGCA\n")
            env = {**os.environ, "RUN_ROOT": str(root / "run-ha")}
            subprocess.run(["bash", str(WRAPPER.with_name("wrapper_avian_ha.sh")), "--prepare-only",
                            str(metadata), str(ha_fasta)], env=env, check=True, capture_output=True, text=True)
            ha_data = next((root / "run-ha").glob("*/local_data"))
            self.assertEqual((ha_data / "sequences_ha.fasta").read_text(),
                             f">{tree_name} {strain} description\nACGT\n>second_bird\nTGCA\n")
            with (ha_data / "metadata.tsv").open() as handle:
                self.assertEqual([r["strain"] for r in csv.DictReader(handle, delimiter="\t")],
                                 [tree_name, "second_bird"])

            raw = root / "AINF.csv"
            raw.write_text(
                "KEY,Subtype,NGS_SEKVENS_RESULTAT,Collection_Date,PROVE_TATT,GISAID_HOST,GISAID_LOCATION,unused\n"
                f'{strain},A/H5N1,,2024-03-01,,chicken,"North America / United States / A, B",ignore\n'
                "second bird,?,H5N5,,2024-02,duck,Europe / Norway,ignore\n"
            )
            env = {**os.environ, "RUN_ROOT": str(root / "run-raw")}
            subprocess.run(["bash", str(WRAPPER), "--prepare-only", str(raw), str(combined)],
                           env=env, check=True, capture_output=True, text=True)
            with next((root / "run-raw").glob("*/local_data/metadata.tsv")).open() as handle:
                one, two = csv.DictReader(handle, delimiter="\t")
            self.assertEqual((one["strain"], one["country"], one["division"]), (tree_name, "USA", "A, B"))
            self.assertEqual((two["strain"], two["subtype"], two["date"]), ("second_bird", "H5N5", "2024-02-XX"))
            self.assertNotIn("unused", one)

    def test_tree_name_collision_fails_during_preparation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / "metadata.tsv"
            metadata.write_text("strain\tsubtype\tdate\tregion\tcountry\tdivision\thost\n"
                                "ross's\tH5N1\t2025\tEurope\tNorway\t?\tavian\n"
                                "ross_s\tH5N5\t2025\tEurope\tNorway\t?\tavian\n")
            env = {**os.environ, "RUN_ROOT": str(root / "runs")}
            result = subprocess.run(["bash", str(WRAPPER), "--prepare-only", str(metadata), str(root)],
                                    env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("both map to tree name 'ross_s'", result.stderr)

    def test_preparation_uses_observed_segments_and_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / "metadata.tsv"
            metadata.write_text(
                "strain\tsubtype\tdate\tregion\tcountry\tdivision\thost\tn_segments\n"
                + "".join(f"{strain}\t{subtype}\t2024\tEurope\tNorway\t?\tavian\t8\n"
                          for strain, subtype in [("one", "H5N1"), ("five", "A / H5N5"),
                                                  ("missing", "H5N1"), ("short", "H5N5")])
            )
            sequences = root / "sequences.fasta"
            with sequences.open("w") as handle:
                for segment in SEGMENTS:
                    for strain in ("five", "short", "missing", "one"):
                        if strain == "missing" and segment == "np":
                            continue
                        sequence = "N" * 2200 if (strain, segment) == ("short", "ns") else "ACGT" * 550
                        print(f">{strain}|{segment}\n{sequence}", file=handle)

            args = ["bash", str(WRAPPER), "--prepare-only", str(metadata), str(sequences)]
            env = {**os.environ, "RUN_ROOT": str(root / "runs")}
            subprocess.run(args, env=env, check=True, capture_output=True, text=True)
            prepared, = (root / "runs").glob("*/local_data")
            with (prepared / "metadata.tsv").open() as handle:
                rows = {row["strain"]: row for row in csv.DictReader(handle, delimiter="\t")}
            self.assertEqual({s: int(r["n_segments"]) for s, r in rows.items()},
                             {"one": 8, "five": 8, "missing": 7, "short": 7})
            self.assertEqual(rows["five"]["virus_subtype"], "H5N5")
            self.assertNotIn(">short\n", (prepared / "sequences_ns.fasta").read_text())

            with sequences.open("a") as handle:
                print(">five|HA\nACGT", file=handle)
            result = subprocess.run(args, env=env, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Duplicate HA FASTA record for five", result.stderr)


if __name__ == "__main__":
    unittest.main()
