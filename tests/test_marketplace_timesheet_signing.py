"""Exercise actual approval tokens and legacy API guards without a bench."""

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit


class TestMarketplaceTimesheetSigning(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe.__path__ = []
        self.frappe.PermissionError = PermissionError
        self.frappe.ValidationError = ValueError
        self.frappe.throw = self.throw
        self.frappe.whitelist = self.whitelist
        self.frappe.get_doc = Mock()
        self.frappe.get_value = Mock()
        self.frappe.db = SimpleNamespace(get_value=Mock(), sql=Mock(), commit=Mock())
        self.utils = ModuleType("frappe.utils")
        for name in ("add_days", "cint", "flt", "nowdate", "getdate", "formatdate", "get_datetime"):
            setattr(self.utils, name, Mock())
        self.utils.get_url = lambda path: "https://verto.example.test" + path
        self.frappe.utils = self.utils
        package = ModuleType("verto.api")
        package.__path__ = []
        approvals = ModuleType("verto.api.timesheet_approval")
        self.enterContext(patch.dict("sys.modules", {
            "frappe": self.frappe,
            "frappe.utils": self.utils,
            "verto.api": package,
            "verto.api.timesheet_approval": approvals,
        }))
        self.automate = self.load_module("automate")
        self.enterContext(patch.dict("sys.modules", {"verto.api.automate": self.automate}))
        self.enterContext(patch.object(self.automate, "get_grouped_timesheet_secret", return_value=b"test-site-secret"))
        self.signing = self.load_module("timesheet_signing")
        self.token = self.automate.create_grouped_timesheet_token(["TS-1"])

    @staticmethod
    def throw(message, exception=ValueError, **kwargs):
        raise exception(message)

    @staticmethod
    def whitelist(**kwargs):
        def decorate(function):
            function.allowed_methods = kwargs.get("methods")
            return function
        return decorate

    @staticmethod
    def load_module(name):
        spec = importlib.util.spec_from_file_location(
            "verto.api." + name,
            Path(__file__).parents[1] / "verto/api" / (name + ".py"),
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_individual_email_url_is_the_canonical_one_record_capability(self):
        url = urlsplit(self.automate.get_timesheet_signing_url("TS-1"))
        query = parse_qs(url.query)
        self.assertEqual(url.path, "/weekly-timesheet-approval")
        self.assertEqual(set(query), {"token"})
        self.assertEqual(self.automate.decode_grouped_timesheet_token(query["token"][0]), ["TS-1"])

    def test_missing_invalid_wrong_record_and_group_tokens_never_reach_public_workflows(self):
        payload, signature = self.token.split(".")
        tampered = payload + "." + ("A" if signature[0] != "A" else "B") + signature[1:]
        tokens = (
            None, "", "invalid", tampered,
            self.automate.create_grouped_timesheet_token(["TS-2"]),
            self.automate.create_grouped_timesheet_token(["TS-1", "TS-2"]),
        )
        with patch.object(self.signing, "get_grouped_timesheets_public") as read, \
             patch.object(self.signing, "sign_grouped_timesheets") as sign:
            for token in tokens:
                with self.subTest(token=token):
                    with self.assertRaises((PermissionError, ValueError)):
                        self.signing.get_timesheet_public("TS-1", token=token)
                    with self.assertRaises((PermissionError, ValueError)):
                        self.signing.sign_timesheet("TS-1", "signature", "Client", "2026-10-05", token=token)
            read.assert_not_called()
            sign.assert_not_called()
        self.frappe.get_doc.assert_not_called()
        self.frappe.get_value.assert_not_called()
        self.frappe.db.get_value.assert_not_called()
        self.frappe.db.sql.assert_not_called()
        self.frappe.db.commit.assert_not_called()

    def test_bare_name_link_explains_how_to_obtain_authorised_access(self):
        with self.assertRaisesRegex(PermissionError, "request a fresh secure approval link"):
            self.signing.get_timesheet_public("TS-1")

    def test_public_response_projects_only_the_validated_single_request_snapshot(self):
        public = {
            "employees": [{"employee": "EMP-1", "employee_name": "Example Employee"}],
            "project_name": "Example Project", "totals": {"total": 12},
            "week_start": "2026-09-28", "week_end": "2026-10-04", "is_already_signed": True,
            "request": "WTA-1", "rejection_reason": "Private legacy response field",
        }
        with patch.object(self.signing, "get_grouped_timesheets_public", return_value=public) as read:
            result = self.signing.get_timesheet_public("TS-1", token=self.token)
        read.assert_called_once_with(self.token)
        self.assertEqual(result, {
            "employee": "EMP-1", "employee_name": "Example Employee", "project_name": "Example Project",
            "total_hours": 12, "custom_monday_date": "2026-09-28", "custom_sunday_date": "2026-10-04",
            "custom_client_signed": 1,
        })
        self.frappe.get_value.assert_not_called()

    def test_signing_uses_post_and_preserves_grouped_validation_and_legacy_status(self):
        self.assertEqual(self.signing.sign_timesheet.allowed_methods, ["POST"])
        with patch.object(self.signing, "sign_grouped_timesheets", return_value={"status": "Success"}) as sign:
            self.assertEqual(
                self.signing.sign_timesheet("TS-1", "signature", "Client", "2026-10-05", token=self.token),
                "Success",
            )
            sign.assert_called_once_with(self.token, "signature", full_name="Client", date_signed="2026-10-05")
            sign.return_value = {"status": "Already signed"}
            self.assertEqual(self.signing.sign_timesheet("TS-1", "signature", token=self.token), "Already signed")
            sign.side_effect = ValueError("Timesheet is not submitted")
            with self.assertRaisesRegex(ValueError, "not submitted"):
                self.signing.sign_timesheet("TS-1", "signature", token=self.token)


if __name__ == "__main__":
    unittest.main()
