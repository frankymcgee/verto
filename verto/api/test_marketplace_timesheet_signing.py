"""Guest approval capabilities, source validation and exact single-record scope."""

import base64
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import frappe
from frappe.tests import IntegrationTestCase

from verto.api import automate, timesheet_approval as approvals, timesheet_signing as signing


SIGNATURE = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n").decode()


class TestMarketplaceTimesheetSigning(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        self.addCleanup(frappe.set_user, previous_user)
        frappe.set_user("Administrator")
        self.enterContext(patch.object(automate, "get_grouped_timesheet_secret", return_value=b"marketplace-approval-test-key"))
        self.commit = self.enterContext(patch.object(frappe.db, "commit"))
        self.notification = self.enterContext(patch.object(signing, "send_grouped_signed_notification"))
        suffix = frappe.generate_hash(length=10)
        project = frappe.get_doc({
            "doctype": "Project", "name": "TEST-MARKET-APPROVAL-" + suffix,
            "project_name": f"Marketplace Approval Regression {suffix}",
        })
        project.db_insert()
        self.timesheets = []
        for index, hours in enumerate((12, 8)):
            timesheet = frappe.get_doc({
                "doctype": "Timesheet", "name": f"TEST-MARKET-TS-{suffix}-{index}",
                "parent_project": project.name, "project_name": project.project_name,
                "employee_name": f"Approval Test Employee {index}",
                "custom_monday_date": "2026-09-28", "custom_sunday_date": "2026-10-04",
                "docstatus": 1, "custom_client_signed": 0, "total_hours": hours,
            })
            timesheet.db_insert()
            row = timesheet.append("time_logs", {
                "from_time": "2026-09-28 06:00:00", "hours": hours, "shift_type": "DS",
            })
            row.name = f"TEST-MARKET-LOG-{suffix}-{index}"
            row.db_insert()
            self.timesheets.append(timesheet)
        self.timesheet = self.timesheets[0]
        self.token = automate.create_grouped_timesheet_token([self.timesheet.name])
        frappe.set_user("Guest")

    def sign(self, token=None, **overrides):
        values = {
            "timesheet_name": self.timesheet.name, "signature_base64": SIGNATURE,
            "full_name": "  Client Supervisor  ", "date_signed": "2026-10-05",
            "token": token if token is not None else self.token,
        }
        values.update(overrides)
        return signing.sign_timesheet(**values)

    def create_request(self):
        frappe.set_user("Administrator")
        request = approvals.create_request(
            [self.timesheet.name], frappe._dict(reply_to_email="original@example.test"), ["client@example.test"],
        )
        frappe.set_user("Guest")
        token = automate.create_grouped_timesheet_token([self.timesheet.name], request_name=request.name)
        return request, token

    def assert_unsigned(self):
        for timesheet in self.timesheets:
            self.assertFalse(frappe.db.get_value("Timesheet", timesheet.name, "custom_client_signed"))
            self.assertFalse(frappe.db.get_value("Timesheet", timesheet.name, "custom_client_signature"))
        self.commit.assert_not_called()
        self.notification.assert_not_called()

    def test_bare_names_fail_before_any_timesheet_lookup(self):
        with patch.object(frappe, "get_doc") as get_doc, patch.object(frappe, "get_value") as get_value:
            with self.assertRaisesRegex(frappe.PermissionError, "fresh secure approval link"):
                signing.get_timesheet_public(self.timesheet.name)
            with self.assertRaisesRegex(frappe.PermissionError, "fresh secure approval link"):
                self.sign(token="")
            get_doc.assert_not_called()
            get_value.assert_not_called()
        self.assert_unsigned()

    def test_guest_must_present_an_authentic_token_for_exactly_one_record(self):
        payload, signature = self.token.split(".")
        invalid_signature = ("A" if signature[0] != "A" else "B") + signature[1:]
        tokens = (
            payload + "." + invalid_signature,
            automate.create_grouped_timesheet_token([self.timesheets[1].name]),
            automate.create_grouped_timesheet_token([doc.name for doc in self.timesheets]),
        )
        with patch.object(frappe, "get_doc") as get_doc:
            for token in tokens:
                with self.subTest(token=token):
                    with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                        signing.get_timesheet_public(self.timesheet.name, token=token)
                    with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                        self.sign(token=token)
            get_doc.assert_not_called()
        self.assert_unsigned()

    def test_guest_secure_link_reads_public_fields_and_signs_only_once(self):
        url = urlsplit(automate.get_timesheet_signing_url(self.timesheet.name))
        token = parse_qs(url.query)["token"][0]
        self.assertEqual(url.path, "/weekly-timesheet-approval")
        self.assertEqual(automate.decode_grouped_timesheet_token(token), [self.timesheet.name])
        public = signing.get_timesheet_public(self.timesheet.name, token=token)
        self.assertEqual(set(public), {
            "employee", "employee_name", "project_name", "total_hours",
            "custom_monday_date", "custom_sunday_date", "custom_client_signed",
        })
        self.assertEqual(public["total_hours"], 12)
        self.assertEqual(public["custom_client_signed"], 0)
        self.assertEqual(self.sign(token=token), "Success")
        self.timesheet.reload()
        signed_fields = (
            self.timesheet.custom_client_signature, self.timesheet.custom_signed_full_name,
            str(self.timesheet.custom_date_signed),
        )
        self.assertEqual(signed_fields, (SIGNATURE, "Client Supervisor", "2026-10-05"))
        self.assertEqual(self.timesheet.docstatus, 1)
        self.assertEqual(self.timesheet.time_logs[0].hours, 12)
        self.assertEqual(self.sign(token=token, full_name="Another Person", date_signed="2026-10-06"), "Already signed")
        self.timesheet.reload()
        self.assertEqual((
            self.timesheet.custom_client_signature, self.timesheet.custom_signed_full_name,
            str(self.timesheet.custom_date_signed),
        ), signed_fields)
        self.assertFalse(frappe.db.get_value("Timesheet", self.timesheets[1].name, "custom_client_signed"))
        self.assertEqual(signing.get_timesheet_public(self.timesheet.name, token=token)["custom_client_signed"], 1)
        self.notification.assert_called_once()
        self.commit.assert_called_once()

    def test_draft_and_cancelled_sources_cannot_be_read_or_newly_signed(self):
        for docstatus in (0, 2):
            with self.subTest(docstatus=docstatus):
                frappe.db.set_value("Timesheet", self.timesheet.name, "docstatus", docstatus)
                with self.assertRaisesRegex(frappe.ValidationError, "not submitted"):
                    signing.get_timesheet_public(self.timesheet.name, token=self.token)
                with self.assertRaisesRegex(frappe.ValidationError, "not submitted"):
                    self.sign()
        self.assert_unsigned()

    def test_signature_name_and_date_validation_precede_writes(self):
        for invalid in (
            {"signature_base64": "not a signature"},
            {"signature_base64": "data:image/png;base64,invalid!"},
            {"signature_base64": "data:image/png;base64,"},
            {"full_name": " "}, {"full_name": "x" * 141},
            {"date_signed": ""}, {"date_signed": "invalid-date"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(frappe.ValidationError):
                self.sign(**invalid)
        self.assert_unsigned()

    def test_single_request_token_keeps_changed_content_protection(self):
        _request, token = self.create_request()
        self.assertEqual(signing.get_timesheet_public(self.timesheet.name, token=token)["total_hours"], 12)
        frappe.db.set_value("Timesheet Detail", self.timesheet.time_logs[0].name, "hours", 13)
        with self.assertRaisesRegex(frappe.ValidationError, "changed"):
            signing.get_timesheet_public(self.timesheet.name, token=token)
        with self.assertRaisesRegex(frappe.ValidationError, "changed"):
            self.sign(token=token)
        self.assert_unsigned()

    def test_replacement_blocks_old_capabilities_and_preserves_historical_snapshot(self):
        _old_request, old_token = self.create_request()
        _replacement, current_token = self.create_request()
        historical = signing.get_timesheet_public(self.timesheet.name, token=old_token)
        self.assertEqual(historical["total_hours"], 12)
        with self.assertRaisesRegex(frappe.ValidationError, "replaced"):
            self.sign(token=old_token)
        with self.assertRaisesRegex(frappe.ValidationError, "replaced"):
            signing.get_timesheet_public(self.timesheet.name, token=self.token)
        with self.assertRaisesRegex(frappe.ValidationError, "replaced"):
            self.sign()
        self.assert_unsigned()
        self.assertEqual(self.sign(token=current_token), "Success")
        self.notification.assert_called_once()
