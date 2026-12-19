import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest import mock


sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "scripts")
)

import scan_history_availability as scanner
import history_scan


class InventoryTests(unittest.TestCase):
    def test_extract_device_ids_deduplicates_and_sorts(self):
        data = {
            "features": [
                {"properties": {"id": "KRM02"}},
                {"properties": {"id": "KRM01"}},
                {"properties": {"id": "KRM02"}},
            ]
        }

        self.assertEqual(
            scanner.extract_device_ids(data),
            ["KRM01", "KRM02"],
        )

    def test_extract_device_ids_rejects_empty_inventory(self):
        with self.assertRaisesRegex(ValueError, "no devices"):
            scanner.extract_device_ids({"features": []})

    def test_extract_device_ids_rejects_malformed_features(self):
        malformed_features = [
            {},
            {"properties": None},
            {"properties": {}},
            {"properties": {"id": " KRM01"}},
            "not-an-object",
        ]

        for feature in malformed_features:
            with self.subTest(feature=feature):
                with self.assertRaisesRegex(ValueError, "feature|properties"):
                    scanner.extract_device_ids({"features": [feature]})


class ProgressTests(unittest.TestCase):
    def test_nationwide_summary_counts_terminal_devices(self):
        devices = {
            "A": {"status": "complete"},
            "B": {"status": "no_observations"},
            "C": {"status": "in_progress"},
            "D": {"status": "error"},
        }
        output = io.StringIO()

        with contextlib.redirect_stdout(output):
            scanner.print_device_summary(
                ["A", "B", "C", "D", "E"],
                devices,
            )

        report = output.getvalue()
        self.assertIn("Completed: 1", report)
        self.assertIn("Pending: 1", report)
        self.assertIn("Progress: 2 / 5 terminal", report)

        with contextlib.redirect_stdout(output):
            scanner.print_device_summary(["A", "B"], devices)

        self.assertIn(
            "All published devices have reached terminal status.",
            output.getvalue(),
        )

    def test_limit_zero_does_not_scan_or_save_state(self):
        state = {
            "schema_version": 1,
            "scan_lower_bound": "2021-01-01",
            "devices": {"A": {"status": "complete"}},
        }
        signs = {"features": [{"properties": {"id": "A"}}]}

        with (
            mock.patch.object(sys, "argv", ["scanner", "--limit", "0"]),
            mock.patch.object(scanner, "load_state", return_value=state),
            mock.patch.object(scanner, "fetch_signs", return_value=signs),
            mock.patch.object(scanner, "advance_device_baseline") as scan,
            mock.patch.object(scanner, "save_state") as save,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            scanner.main()

        scan.assert_not_called()
        save.assert_not_called()

    def test_device_file_prints_selected_and_nationwide_summaries(self):
        state = {
            "schema_version": 1,
            "scan_lower_bound": "2021-01-01",
            "devices": {"A": {"status": "complete"}},
        }
        signs = {
            "features": [
                {"properties": {"id": "A"}},
                {"properties": {"id": "B"}},
            ]
        }

        with (
            mock.patch.object(
                sys,
                "argv",
                ["scanner", "--device-file", "devices.txt"],
            ),
            mock.patch.object(scanner, "load_state", return_value=state),
            mock.patch.object(scanner, "fetch_signs", return_value=signs),
            mock.patch.object(
                scanner,
                "load_device_ids_from_file",
                return_value=["A"],
            ),
            mock.patch.object(
                scanner,
                "advance_device_baseline",
                return_value={
                    "state": state["devices"]["A"],
                    "requests_used": 0,
                },
            ),
            mock.patch.object(scanner, "save_state"),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            scanner.main()

        self.assertIn("Selected device summary:", output.getvalue())
        self.assertIn("Nationwide device summary:", output.getvalue())


class DelayTests(unittest.TestCase):
    def test_delay_covers_requests_across_device_calls(self):
        device_state = {
            "status": "in_progress",
            "scan_cursor_date": "2021-01-01",
        }

        with (
            mock.patch.object(
                history_scan,
                "current_utc_date",
                return_value=history_scan.date(2021, 1, 2),
            ),
            mock.patch.object(
                history_scan,
                "check_device_date",
                side_effect=[
                    {"status": "empty", "error": None},
                    {"status": "observed", "error": None,
                             "earliest_effect_date": "2021-01-02T00:00:00Z"},
                ],
            ),
            mock.patch.object(history_scan.time, "sleep") as sleep,
        ):
            history_scan.advance_device_baseline(
                "A",
                device_state,
                max_days=2,
                request_delay=0.5,
                delay_before_first_request=True,
            )

        self.assertEqual(sleep.call_args_list, [mock.call(0.5), mock.call(0.5)])


if __name__ == "__main__":
    unittest.main()
