"""The local Codex workflow evidence log stays out of Git."""

import shutil
import subprocess
from pathlib import Path

from django.test import SimpleTestCase

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_PATH = ".codex/workflow-evidence.md"


class WorkflowEvidenceGitignoreTests(SimpleTestCase):
    def test_workflow_evidence_is_ignored_by_git(self):
        git = shutil.which("git")
        if git is None:
            reason = "skip: git executable is not available"
            print(reason)
            self.skipTest(reason)

        work_tree = subprocess.run(
            [git, "rev-parse", "--is-inside-work-tree"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        if work_tree.returncode != 0 or work_tree.stdout.strip() != "true":
            reason = (
                "skip: git work tree is not available "
                f"at {REPO_ROOT} (rev-parse exit {work_tree.returncode})"
            )
            print(reason)
            self.skipTest(reason)

        ignored = subprocess.run(
            [git, "check-ignore", "-q", EVIDENCE_PATH],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(
            ignored.returncode,
            0,
            "git check-ignore -q .codex/workflow-evidence.md "
            f"exited {ignored.returncode}",
        )
