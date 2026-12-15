"""Check release assembly control flow using stubs and tiny local Git repos."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "subtree_update.sh"


class AssemblyFailures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="torsten-assembly-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copyfile(SCRIPT, self.root / SCRIPT.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "calls.jsonl"
        git = self.bin / "git"
        git.write_text(
            '#!/usr/bin/env python3\n'
            'import json, os, pathlib, sys\n'
            'log = pathlib.Path(os.environ["CALL_LOG"])\n'
            'with log.open("a") as out:\n'
            '    out.write(json.dumps(sys.argv[1:]) + "\\n")\n'
            'count = len(log.read_text().splitlines())\n'
            'sys.exit(23 if count == int(os.environ["FAIL_AT"]) else 0)\n'
        )
        git.chmod(0o755)
        self.markers = []
        for tree in ("cmdstan", "stanc3"):
            directory = self.root / tree
            directory.mkdir()
            marker = directory / "untracked"
            marker.write_text("keep this user file")
            self.markers.append(marker)

    def launch(self, *args, fail_at=0):
        self.log.unlink(missing_ok=True)
        result = subprocess.run(
            ["bash", SCRIPT.name, *args], cwd=self.root,
            env={**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                 "CALL_LOG": str(self.log), "FAIL_AT": str(fail_at)},
            capture_output=True, text=True, timeout=20,
        )
        calls = ([json.loads(line) for line in self.log.read_text().splitlines()]
                 if self.log.exists() else [])
        return result, calls

    def test_success_keeps_component_order_and_default_branches(self):
        result, calls = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        additions = [call for call in calls if call[:2] == ["subtree", "add"]]
        self.assertEqual([call[-2:] for call in additions], [
            ["cmdstan", "torsten-develop"], ["stan", "torsten-develop"],
            ["math", "torsten-develop"], ["torsten_math", "develop"],
            ["stanc3", "torsten-develop"],
        ])
        self.assertTrue(all(marker.exists() for marker in self.markers))

    def test_custom_component_branches(self):
        branches = ["cmdstan-next", "stan-next", "math-next", "torsten-next"]
        result, calls = self.launch(*branches)
        self.assertEqual(result.returncode, 0, result.stderr)
        additions = [call for call in calls if call[:2] == ["subtree", "add"]]
        self.assertEqual([call[-1] for call in additions],
                         branches + ["torsten-develop"])

    def test_explicit_compiler_ref(self):
        refs = ["cmdstan-next", "stan-next", "math-next", "torsten-next", "dogfood"]
        result, calls = self.launch(*refs)
        self.assertEqual(result.returncode, 0, result.stderr)
        additions = [call for call in calls if call[:2] == ["subtree", "add"]]
        self.assertEqual([call[-1] for call in additions], refs)

    def test_every_git_failure_stops_before_the_next_operation(self):
        result, success_calls = self.launch()
        self.assertEqual(result.returncode, 0, result.stderr)
        for step in range(1, len(success_calls) + 1):
            with self.subTest(step=step, command=success_calls[step - 1]):
                result, calls = self.launch(fail_at=step)
                self.assertEqual(result.returncode, 23, result.stderr)
                self.assertEqual(calls, success_calls[:step])
                self.assertTrue(all(marker.exists() for marker in self.markers))

    def test_incomplete_branch_list_does_not_change_the_repository(self):
        # A partial branch list cannot specify the four component refs.
        for count in (1, 2, 3, 6):
            with self.subTest(count=count):
                result, calls = self.launch(*(["develop"] * count))
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("Usage:", result.stderr)
                self.assertEqual(calls, [])
                self.assertTrue(all(marker.exists() for marker in self.markers))

    def test_empty_refs_stop_before_git(self):
        for count in (4, 5):
            for position in range(count):
                with self.subTest(count=count, position=position + 1):
                    refs = ["develop"] * count
                    refs[position] = ""
                    result, calls = self.launch(*refs)
                    self.assertEqual(calls, [])
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"argument {position + 1}", result.stderr)


class LocalGitAssembly(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="torsten-local-git-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "assembly"
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.invalid",
                    "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.invalid"}
        self.init_repo(self.root, "master", {
            "cmdstan/stan/lib/stan_math/stan/math/torsten/old": "old",
            "stanc3/old": "old", "keep": "unrelated tracked content",
            SCRIPT.name: SCRIPT.read_text(),
        })

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=self.env,
                              capture_output=True, text=True, check=True, timeout=15)

    def init_repo(self, path, branch, files):
        path.mkdir()
        self.git(path, "init", "-q", "-b", branch)
        for name, content in files.items():
            dest = path / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content)
        self.git(path, "add", ".")
        self.git(path, "commit", "-qm", "fixture")

    def launch(self, *refs):
        return subprocess.run(["bash", SCRIPT.name, *refs], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=45)

    def local_sources(self, *, tags=False):
        """Return refs to the first version, then advance every default branch."""
        sources = {
            "cmdstan": ("torsten-develop", {"version": "cmdstan", "stan/old": "old"}),
            "stan": ("torsten-develop", {"version": "stan", "lib/stan_math/old": "old"}),
            "math": ("torsten-develop", {"version": "math", "stan/math/torsten/old": "old"}),
            "torsten_math": ("develop", {"version": "torsten_math"}),
            "stanc3": ("torsten-develop", {"version": "stanc3"}),
        }
        refs = []
        for name, (branch, files) in sources.items():
            repo = self.base / name
            self.init_repo(repo, branch, files)
            self.git(self.root, "remote", "add", name, str(repo))
            if tags:
                refs.append(f"{name}-reviewed")
                self.git(repo, "tag", "-a", refs[-1], "-m", "reviewed")
            else:
                refs.append(self.git(repo, "rev-parse", "HEAD").stdout.strip())
            (repo / "version").write_text(name + "-new")
            self.git(repo, "commit", "-qam", "advance branch")
        return refs

    def test_empty_refs_leave_checkout_unchanged(self):
        refs = self.local_sources()
        (self.root / "stanc3/untracked").write_text("keep this file")

        def snapshot():
            return (self.git(self.root, "rev-parse", "HEAD").stdout,
                    (self.root / ".git/index").read_bytes(),
                    {p.relative_to(self.root): p.read_bytes()
                     for p in self.root.rglob("*")
                     if ".git" not in p.parts and p.is_file()})

        before = snapshot()
        for count in (4, 5):
            for position in range(count):
                with self.subTest(count=count, position=position + 1):
                    args = refs[:count]
                    args[position] = ""
                    result = self.launch(*args)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertEqual(snapshot(), before)

    def test_assembles_five_real_local_subtrees(self):
        self.local_sources()
        self.check_assembly([])

    def test_assembles_exact_revisions_including_compiler(self):
        self.check_assembly(self.local_sources())

    def test_assembles_annotated_tags(self):
        self.check_assembly(self.local_sources(tags=True))

    def test_omitted_compiler_uses_latest_branch(self):
        self.check_assembly(self.local_sources()[:4])

    def check_assembly(self, refs):
        result = self.launch(*refs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name, prefix in {
            "cmdstan": "cmdstan", "stan": "cmdstan/stan",
            "math": "cmdstan/stan/lib/stan_math",
            "torsten_math": "cmdstan/stan/lib/stan_math/stan/math/torsten",
            "stanc3": "stanc3",
        }.items():
            default = not refs or (name == "stanc3" and len(refs) == 4)
            expected = name + "-new" if default else name
            self.assertEqual((self.root / prefix / "version").read_text(), expected)
        self.assertEqual((self.root / "keep").read_text(), "unrelated tracked content")
        self.assertEqual(self.git(self.root, "status", "--porcelain").stdout, "")

    def test_tracked_edits_are_preserved_before_any_removal(self):
        before = self.git(self.root, "rev-parse", "HEAD").stdout
        for staged in (False, True):
            with self.subTest(staged=staged):
                (self.root / "keep").write_text("user edits")
                if staged:
                    self.git(self.root, "add", "keep")
                result = self.launch()
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.git(self.root, "rev-parse", "HEAD").stdout, before)
                self.assertEqual((self.root / "keep").read_text(), "user edits")
                self.assertTrue((self.root / "stanc3/old").exists())

    def test_untracked_files_survive_failed_assembly(self):
        marker = self.root / "cmdstan/untracked"
        marker.write_text("keep this user file")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(marker.read_text(), "keep this user file")


if __name__ == "__main__":
    unittest.main()
