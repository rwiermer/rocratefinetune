import argparse, json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from crateprep import reproduce as runner, isolation
from crateprep.core import META

DEMO = Path(__file__).resolve().parents[1] / "examples/verification/crate"


def options(*args):
    parser = argparse.ArgumentParser()
    runner.command(parser.add_subparsers())
    return parser.parse_args(["reproduce", *map(str, args)])


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.crate = self.root / "crate"
        self.dest = self.root / "report"
        shutil.copytree(DEMO, self.crate)

    def change(self, name, data):
        f = self.crate / name
        f.write_text(data)
        desc = self.crate / META
        doc = json.loads(desc.read_bytes())
        next(n for n in doc["@graph"] if n["@id"] == name).update(
            sha256=isolation.sha(f), contentSize=str(f.stat().st_size)
        )
        desc.write_text(json.dumps(doc))

    def run_step(self, *extra):
        return runner.run(
            options(self.crate, "--execute", "--output", self.dest, *extra)
        )


class Planning(Workspace):
    def test_dry(self):
        with patch.object(isolation, "preflight", side_effect=AssertionError):
            report, status = runner.run(options(self.crate, "--output", self.dest))
        self.assertEqual(status, 0)
        self.assertEqual(report["status"], "planned")
        self.assertFalse(self.dest.exists())
        self.assertEqual(
            [x["script"] for x in report["plan"]["steps"]], ["clean.py", "summarize.py"]
        )

    def test_reverse_order(self):
        d = self.crate / META
        doc = json.loads(d.read_bytes())
        doc["@graph"].reverse()
        d.write_text(json.dumps(doc))
        self.assertEqual(runner.plan(self.crate)["steps"][0]["script"], "clean.py")

    def test_modified_input(self):
        (self.crate / "data/raw.csv").write_text("changed")
        with self.assertRaises(ValueError):
            self.run_step()
        self.assertFalse(self.dest.exists())

    def test_multiple_producers(self):
        d = self.crate / META
        doc = json.loads(d.read_bytes())
        doc["@graph"].append(dict(doc["@graph"][-1], **{"@id": "#record-3"}))
        d.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            runner.plan(self.crate)

    def test_unsafe_destination(self):
        for dest in [self.root, self.crate / "rerun"]:
            with self.assertRaises(ValueError):
                runner.run(options(self.crate, "--execute", "--output", dest))

    def test_blocked(self):
        with (
            patch.object(
                isolation, "preflight", side_effect=RuntimeError("unavailable")
            ),
            patch.object(isolation, "execute", side_effect=AssertionError),
        ):
            result, code = self.run_step()
            self.assertEqual((code, result["status"]), (4, "blocked"))
            self.assertEqual(
                json.loads((self.dest / "reproduction.json").read_bytes()), result
            )
            self.assertFalse((self.dest / "outputs").exists())

    def test_timeout(self):
        with (
            patch.object(isolation, "preflight", return_value={}),
            patch.object(isolation, "execute", return_value=None),
        ):
            result, code = self.run_step()
            self.assertEqual((code, result["status"]), (4, "timeout"))
            self.assertFalse((self.dest / "outputs").exists())

    def test_policy_limits(self):
        for option in [
            ("--file-mib", 0),
            ("--cpu-seconds", 9999),
            ("--memory-mib", -1),
            ("--rtol", "1"),
            ("--atol", "NaN"),
            ("--atol", "0.2"),
            ("--numeric", "data/raw.csv:celsius"),
        ]:
            with self.subTest(option=option), self.assertRaises(ValueError):
                self.run_step(*option)

    def test_numeric(self):
        policy = runner.rules({"x.csv"}, ["x.csv:value"], "0.01", "0.05")

        def check(body):
            return runner.check_values("id,value\n01,10\n02,0", body, "x.csv", policy)[
                "status"
            ]

        self.assertEqual(check("id,value\n01,10.51\n02,0.01"), "within_tolerance")
        for case in (
            "01,10.51001\n02,0",
            "01,10\n02,0.02",
            "1,10\n02,0",
            "02,0\n01,10",
        ):
            self.assertEqual(check("id,value\n" + case), "different")
        for case in (
            "id,value\n01,10",
            "id,value\n01,NaN\n02,0",
            "id,other\n01,10\n02,0",
        ):
            with self.assertRaises(ValueError):
                check(case)

    def test_scalar(self):
        policy = runner.rules({"v.txt"}, ["v.txt"], "1e-3", "0")
        self.assertEqual(
            runner.check_values("0", "-0.001", "v.txt", policy)["status"],
            "within_tolerance",
        )


@unittest.skipUnless(
    os.environ.get("CRATEPREP_TEST_SANDBOX") == "1",
    "Opt in to synthetic Linux sandbox tests",
)
class Live(Workspace):
    def test_real_run(self):
        original = {p: isolation.sha(p) for p in self.crate.rglob("*") if p.is_file()}
        r, code = self.run_step("--fail-on-contradiction")
        self.assertEqual((code, r["status"]), (3, "exact"), r)
        self.assertEqual(len(r["executions"]), 2)
        self.assertEqual(
            r["executions"][0]["outputs"]["intermediate/clean.csv"],
            r["executions"][1]["inputs"]["intermediate/clean.csv"],
        )
        self.assertEqual(r["claim_checks"]["counts"]["rerun_contradictions"], 1)
        self.assertEqual(
            original,
            {p: isolation.sha(p) for p in self.crate.rglob("*") if p.is_file()},
        )

    def test_tolerance(self):
        self.change("results/means.csv", "station,mean [°C]\nA,11.01\nB,12\n")
        r, code = self.run_step()
        self.assertEqual((r["status"], code), ("mismatch", 3))
        self.dest = self.root / "tolerant"
        r, code = self.run_step(
            "--numeric", "results/means.csv:mean [°C]", "--atol", "0.01"
        )
        self.assertEqual((r["status"], code), ("within_tolerance", 0))
        self.assertFalse(r["comparisons"][-1]["byte_match"])

    def test_no_stale_outputs(self):
        self.change("clean.py", "pass\n")
        r, code = self.run_step()
        self.assertEqual((code, r["status"]), (4, "failed"))
        self.assertFalse((self.dest / "outputs").exists())

    def test_cpu_and_wall(self):
        self.change("clean.py", "import time\ntime.sleep(10)\n")
        result, status = self.run_step("--wall-seconds", "1")
        self.assertEqual((result["status"], status), ("timeout", 4))

    def test_limit(self):
        self.change(
            "clean.py", "open('intermediate/clean.csv','wb').write(b'x'*2097152)\n"
        )
        result, status = self.run_step("--file-mib", "1")
        self.assertEqual((result["status"], status), ("failed", 4))

    def test_environment(self):
        src = (self.crate / "clean.py").read_text()
        self.change(
            "clean.py",
            """import os
assert 'CRATEPREP_PRIVATE' not in os.environ
assert not os.path.exists('results/means.csv')
assert not os.path.exists('summarize.py')
assert os.stat('intermediate/clean.csv').st_size == 0
"""
            + src,
        )
        with patch.dict(os.environ, CRATEPREP_PRIVATE="test"):
            r, code = self.run_step()
        self.assertEqual((code, r["status"]), (0, "exact"), r)

    def test_illegal_writes_blocked_at_planning(self):
        self.change(
            "clean.py", "open('data/raw.csv','a')\nopen('intermediate/clean.csv','w')\n"
        )
        with self.assertRaises(ValueError):
            self.run_step()

    def test_memory_limit(self):
        self.change(
            "clean.py",
            "a=bytearray(160*1024*1024)\nopen('intermediate/clean.csv','w').write('x')",
        )
        result, code = self.run_step("--memory-mib", "96")
        self.assertEqual((result["status"], code), ("failed", 4))

    def test_cpu_limit(self):
        self.change("clean.py", "while True: pass")
        result, code = self.run_step("--cpu-seconds", "1", "--wall-seconds", "6")
        self.assertEqual((result["status"], code), ("failed", 4))
