"""The Vedamore control's recorded output must match the command.

``methodology/vedamore-control.md`` prints the control's output as the
finding. A note that drifts from the code is worse than no note, so the
block is checked against a fresh run.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / "methodology" / "vedamore_control.py"
NOTE = ROOT / "methodology" / "vedamore-control.md"


class VedamoreControlTests(unittest.TestCase):
    def test_note_quotes_the_current_output(self):
        run = subprocess.run(
            [sys.executable, str(CONTROL)],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        note = NOTE.read_text(encoding="utf-8")
        self.assertIn(
            run.stdout.strip(),
            note,
            "methodology/vedamore-control.md no longer matches the control output",
        )

    def test_control_is_described_in_the_readme(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("methodology/vedamore_control.py", readme)


if __name__ == "__main__":
    unittest.main()
