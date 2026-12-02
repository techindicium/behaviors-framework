"""The collection window on Databricks: `--window-days` reaches the job configuration (`window_days`), an empty value
leaves the job default, zero is refused, and the bundle passes the run parameter with the default of 30 days.
Only made-up values; no network, no clock."""

from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # the sibling modules, also when run alone with -I
from paths import PEOPLE, ROOT
sys.path.insert(0, str(PEOPLE))

import job  # noqa: E402
from adapters import databricks_job  # noqa: E402

BASE = ["--catalog", "c", "--schema", "s"]
BUNDLE = ROOT / "installation" / "example-databricks" / "databricks.yml"


class WindowDays(unittest.TestCase):
    def test_the_value_reaches_the_job_configuration(self):
        a = databricks_job.parse_args(BASE + ["--window-days", "150"])
        self.assertEqual(databricks_job._config(a), {"window_days": 150})
        self.assertEqual(job._config(databricks_job._config(a))["window_days"], 150)

    def test_empty_or_absent_leaves_the_job_default(self):
        for extra in ([], ["--window-days", ""]):
            with self.subTest(extra=extra):
                a = databricks_job.parse_args(BASE + extra)
                self.assertNotIn("window_days", databricks_job._config(a))
                self.assertEqual(job._config(databricks_job._config(a))["window_days"], job.DEFAULTS["window_days"])

    def test_zero_and_negative_are_refused(self):
        for bad in ("0", "-3", "thirty"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                databricks_job.parse_args(BASE + ["--window-days", bad])

    def test_the_bundle_passes_the_run_parameter_with_30_by_default(self):
        text = BUNDLE.read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertIn('- name: window_days\n          default: "30"', text)
        self.assertIn('- --window-days\n              - "{{job.parameters.window_days}}"', text)


if __name__ == "__main__":
    unittest.main()
