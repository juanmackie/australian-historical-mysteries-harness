"""The Case 009 locus control's recorded output must match the command.

``methodology/mahogany-locus-control.md`` prints the control's output as the
finding. A note that drifts from the code is worse than no note, so the block
is checked against a fresh run.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / "methodology" / "mahogany_locus_control.py"
NOTE = ROOT / "methodology" / "mahogany-locus-control.md"
CASE_README = ROOT / "cases" / "009-mahogany-ship" / "README.md"


class MahoganyLocusControlTests(unittest.TestCase):
    def run_control(self):
        return subprocess.run(
            [sys.executable, str(CONTROL)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )

    def test_note_quotes_the_current_output(self):
        run = self.run_control()
        self.assertEqual(run.returncode, 0, run.stderr)
        note = NOTE.read_text(encoding="utf-8")
        self.assertIn(
            run.stdout.strip(),
            note,
            "methodology/mahogany-locus-control.md no longer matches the control output",
        )

    def test_control_is_referenced_from_the_case(self):
        readme = CASE_README.read_text(encoding="utf-8")
        self.assertIn("mahogany_locus_control.py", readme)
        self.assertIn("mahogany-locus-control.md", readme)

    def test_no_declination_is_claimed_for_the_1847_report(self):
        # The report is a place description and IGRF starts in 1900: the control
        # must say the field step does not apply rather than print a value.
        run = self.run_control()
        self.assertIn("not computable", run.stdout)
        self.assertIn("No compass bearing appears in the record", run.stdout)


if __name__ == "__main__":
    unittest.main()
