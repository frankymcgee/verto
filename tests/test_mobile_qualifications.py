"""Exercise self-service credentials and review boundaries without a bench."""

import calendar
import copy
import importlib.util
import io
import json
import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch


ROOT = Path(__file__).parents[1]
TODAY = "2026-11-30"


class AttrDict(dict):
    def __getattr__(self, key):
        return self.get(key)

    def __setattr__(self, key, value):
        self[key] = value


class ValidationError(Exception):
    pass


def getdate(value=None):
    if value is None:
        return date.fromisoformat(TODAY)
    return date.fromisoformat(value) if isinstance(value, str) else value


def add_months(value, months):
    current = getdate(value)
    total = current.year * 12 + current.month - 1 + months
    year, month = total // 12, total % 12 + 1
    return date(year, month, min(current.day, calendar.monthrange(year, month)[1]))


class TestMobileQualifications(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("sys.path", [str(ROOT), *sys.path]))
        self.frappe = ModuleType("frappe")
        self.frappe._ = lambda value: value
        self.frappe._dict = AttrDict
        self.frappe.bold = lambda value: value
        self.frappe.whitelist = lambda **kwargs: lambda function: function
        self.frappe.session = SimpleNamespace(user="worker@example.test")
        self.frappe.local = SimpleNamespace(response_headers={}, response=AttrDict())
        self.frappe.flags = AttrDict(in_uninstall=False)
        self.frappe.PermissionError = PermissionError
        self.frappe.ValidationError = ValidationError
        self.frappe.get_roles = Mock(return_value=["Employee"])
        self.frappe.has_permission = Mock(return_value=True)
        self.frappe.throw = lambda message, exc=ValidationError, **kwargs: self.throw(message, exc)
        self.frappe.get_system_settings = Mock(return_value="")
        self.frappe.request = SimpleNamespace(files={})
        utils = ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        utils.cstr = lambda value: str(value)
        utils.today = lambda: TODAY
        utils.getdate = getdate
        utils.add_days = lambda value, days: getdate(value) + timedelta(days=days)
        utils.add_months = add_months
        utils.date_diff = lambda left, right: (getdate(left) - getdate(right)).days
        utils.formatdate = str
        utils.now_datetime = lambda: datetime(2026, 11, 30, 9, 0)
        file_api = ModuleType("frappe.core.api.file")
        file_api.get_max_file_size = lambda: 1024
        self.enterContext(patch.dict("sys.modules", {
            "frappe": self.frappe, "frappe.utils": utils, "frappe.core.api.file": file_api,
        }))
        self.credentials = self.load("verto.api.qualifications", "verto/api/qualifications.py")
        self.profile = self.load("verto.api.mobile.profile", "verto/api/mobile/profile.py")
        self.mobilisation = self.load("verto.api.mobilisation", "verto/api/mobilisation.py")
        self.api = self.load("verto.api.mobile.qualifications", "verto/api/mobile/qualifications.py")
        self.evidence_guard = self.load("qualification_evidence_under_test", "verto/api/qualification_evidence.py")
        self.skill = AttrDict(name="First Aid", skill_name="First Aid", is_qualification=1,
            qualification_category="Certification", requires_evidence=1, has_expiry=1,
            default_validity_months=12, expiry_warning_days=60)
        self.rules = self.credentials.QualificationRules(name="First Aid", is_qualification=True,
            category="Certification", requires_evidence=True, has_expiry=True,
            default_validity_months=12, expiry_warning_days=60)
        self.credentials._get_rules = Mock(side_effect=lambda names: {name: self.rules for name in names if name == "First Aid"})
        self.inductions = []
        self.frappe.get_all = Mock(side_effect=lambda doctype, **kwargs: self.inductions if doctype == self.mobilisation.REQUIREMENT else [self.skill])
        self.employee = AttrDict(doctype="Employee", name="EMP-001", employee_name="Worker",
            user_id=self.frappe.session.user, status="Active", qualifications=[], bank_ac_no="secret")
        self.employee.meta = SimpleNamespace(has_field=lambda field: field == "qualifications")
        self.previous_rows = []
        self.previous_user_id = self.employee.user_id
        self.employee.get_doc_before_save = lambda: self.previous_doc()
        self.employee.append = self.append
        self.employee.save = Mock(side_effect=self.save_employee)
        self.files = {}
        self.receipts = {}
        self.created_files = []
        self.frappe.get_doc = Mock(side_effect=self.get_doc)
        self.frappe.db = SimpleNamespace(exists=Mock(side_effect=self.exists), get_value=Mock(side_effect=self.get_value))
        self.upload = self.make_file()

    def test_induction_options_require_private_evidence_and_respect_disabled_configuration(self):
        self.inductions.append(AttrDict(credential="First Aid", customer="Example", site="Site A", enabled=1))
        self.assertEqual(self.api.get_my_qualifications()["options"][0]["induction"], "Example · Site A")
        with self.assertRaisesRegex(ValidationError, "Upload the certificate"):
            self.submit(evidence=None)
        self.inductions[0].enabled = 0
        self.assertEqual(self.api.get_my_qualifications()["options"], [])
        with self.assertRaisesRegex(ValidationError, "no longer available"):
            self.submit()

    def test_readiness_uses_current_verified_certificate_through_requested_date(self):
        current = AttrDict(is_current=1, verification_status="Verified", expiry_date="2026-12-15",
                           evidence="/private/files/current.pdf")
        renewal = AttrDict(is_current=0, verification_status="Pending Verification")
        status = self.mobilisation.credential_status
        options = {"evidence_required": True, "evidence_urls": {current.evidence}}
        self.assertEqual(status([renewal], self.rules, getdate(), **options), "Pending Verification")
        self.assertEqual(status([current, renewal], self.rules, getdate("2026-12-15"), **options), "Expiring Soon")
        self.assertEqual(status([current, renewal], self.rules, getdate("2026-12-16"), **options), "Expired")
        self.assertEqual(status([current], self.rules, getdate(), evidence_required=True), "Evidence missing")

    def test_readiness_combines_customer_and_selected_site_requirements(self):
        self.employee.check_permission = Mock()
        self.employee.apply_fieldlevel_read_permissions = Mock()
        original_get_doc = self.frappe.get_doc.side_effect
        self.frappe.get_doc.side_effect = lambda doctype, name: (
            original_get_doc(doctype, name) if doctype == "Employee" else SimpleNamespace(check_permission=Mock())
        )
        self.frappe.get_list = Mock(return_value=[
            AttrDict(name="CUSTOMER", credential="First Aid", site=None, kind="Qualification"),
            AttrDict(name="SITE-A", credential="Site A Induction", site="Site A", kind="Induction"),
            AttrDict(name="SITE-B", credential="Site B Induction", site="Site B", kind="Induction"),
        ])
        self.frappe.db.count = Mock(return_value=3)
        result = self.mobilisation.get_employee_profile("EMP-001", customer="Example", site="Site A")
        self.assertEqual(result["readiness"]["status"], "Action required")
        self.assertEqual([item.name for item in result["readiness"]["requirements"]], ["CUSTOMER", "SITE-A"])
        self.assertNotIn("bank_ac_no", result["profile"])
        self.employee.check_permission.assert_called_once_with("read")
        self.frappe.db.count.return_value = 4
        with self.assertRaises(PermissionError):
            self.mobilisation.get_employee_profile("EMP-001", customer="Example", site="Site A")

    def test_assignment_readiness_checks_both_dates_and_respects_employee_permissions(self):
        self.employee.has_permission = Mock(return_value=True)
        self.employee.apply_fieldlevel_read_permissions = Mock()
        self.employee.qualifications = [AttrDict(
            qualification="First Aid", is_current=1, verification_status="Verified",
            issue_date="2026-12-02", expiry_date="2026-12-15",
        )]
        original_get_doc = self.frappe.get_doc.side_effect
        project = AttrDict(customer="Example", check_permission=Mock(), apply_fieldlevel_read_permissions=Mock())
        self.frappe.get_doc.side_effect = lambda doctype, name: (
            original_get_doc(doctype, name) if doctype == "Employee" else project
        )
        requirement = AttrDict(name="CUSTOMER", credential="First Aid", site=None, kind="Qualification")
        self.frappe.get_list = Mock(side_effect=lambda doctype, **kwargs: (
            ["EMP-001"] if doctype == "Employee" else [requirement]
        ))
        self.frappe.db.count = Mock(return_value=1)
        check = self.mobilisation.get_assignment_readiness
        for start, end, status in [
            ("2026-12-01", "2026-12-03", "Not yet valid"),
            ("2026-12-02", "2026-12-15", "Expiring Soon"),
            ("2026-12-02", "2026-12-16", "Expired"),
        ]:
            with self.subTest(status=status):
                result = check(["EMP-001", "UNREADABLE"], "PROJ-001", "Site A", start, end)
                self.assertEqual(list(result), ["EMP-001"])
                self.assertEqual(result["EMP-001"]["requirements"][0].status, status)
                expected = "Action pending" if status == "Expiring Soon" else "Requirements unmet"
                self.assertEqual(result["EMP-001"]["status"], expected)
                self.assertNotIn("profile", result["EMP-001"])
        self.assertNotIn("status", requirement)
        self.employee.has_permission.return_value = False
        self.assertEqual(check(["EMP-001"], "PROJ-001", "Site A", "2026-12-02", "2026-12-15"), {})

    def load(self, name, path):
        spec = importlib.util.spec_from_file_location(name, ROOT / path)
        module = importlib.util.module_from_spec(spec)
        self.enterContext(patch.dict("sys.modules", {name: module}))
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def throw(message, exception):
        raise exception(message)

    def previous_doc(self):
        return AttrDict(user_id=self.previous_user_id, qualifications=self.previous_rows,
            meta=self.employee.meta)

    def append(self, field, values):
        self.assertEqual(field, "qualifications")
        row = AttrDict(values)
        row.name = f"ROW-{len(self.employee.qualifications) + 1}"
        self.employee.qualifications.append(row)
        return row

    def save_employee(self, **kwargs):
        self.credentials.validate_employee_qualifications(self.employee)
        self.previous_rows = copy.deepcopy(self.employee.qualifications)
        self.previous_user_id = self.employee.user_id
        return self.employee

    def exists(self, doctype, name):
        if doctype == "DocType":
            return True
        return name in (self.files if doctype == "File" else self.receipts)

    def get_value(self, doctype, filters, fields, **kwargs):
        if doctype == "Employee":
            self.assertEqual(filters["user_id"], self.frappe.session.user)
            return self.employee.name
        self.assertEqual(doctype, "File")
        for file in self.files.values():
            if all(not file.get(key) if isinstance(value, list) else file.get(key) == value for key, value in filters.items()):
                return file.name
        return None

    def get_doc(self, doctype, name=None, **kwargs):
        if isinstance(doctype, dict):
            values = doctype
            if values["doctype"] == "File":
                file = self.make_file(file_name=values["file_name"], content=values["content"],
                    file_url=f"/private/files/upload-{len(self.files)}.pdf")
                self.created_files.append(file)
                file.insert = Mock(return_value=file)
                return file
            receipt = AttrDict(values)
            receipt.name = receipt.receipt_id
            receipt.insert = Mock(side_effect=lambda **kwargs: self.receipts.setdefault(receipt.name, receipt))
            return receipt
        if doctype == "Employee":
            self.assertEqual(name, self.employee.name)
            return self.employee
        if doctype == "File":
            return self.files[name]
        return self.receipts[name]

    def make_file(self, **values):
        content = values.pop("content", b"%PDF-1.4 certificate")
        file = AttrDict(name=f"FILE-{len(self.files) + 1}", owner=self.frappe.session.user,
            file_url="/private/files/certificate.pdf", file_name="certificate.pdf", file_size=len(content),
            is_private=1, is_folder=0, attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        file.update(values)
        file.save = Mock(return_value=file)
        file.get_content = Mock(return_value=content)
        self.files[file.name] = file
        return file

    def values(self, **changes):
        return {"qualification": "First Aid", "issue_date": "2026-01-01", "expiry_date": "2027-01-01",
            "evidence": self.upload.file_url, **changes}

    def submit(self, request_id="request-1234567890", **changes):
        return self.api.submit_qualification(self.values(**changes), request_id)

    def existing(self, **changes):
        row = self.append("qualifications", dict(qualification="First Aid", qualification_category="Certification",
            verification_status="Verified", verified_by="hr@example.test", verified_on="2025-01-01 09:00:00",
            expiry_date="2026-12-10", is_current=1, does_not_expire=0, evidence="/private/files/old.pdf",
            **changes))
        self.previous_rows = copy.deepcopy(self.employee.qualifications)
        return row

    def reviewer(self):
        self.frappe.session.user = "hr@example.test"
        self.frappe.get_roles.return_value = ["HR User"]

    def test_read_projects_own_records_without_sensitive_employee_fields_and_recalculates_renewals(self):
        self.existing()
        result = self.api.get_my_qualifications()
        self.assertEqual(result["employee"], {"name": "EMP-001", "employee_name": "Worker", "status": "Active"})
        self.assertEqual(result["records"][0]["validity_status"], "Expiring Soon")
        self.assertEqual(result["records"][0]["days_until_expiry"], 10)
        self.assertIn("row_name=ROW-1", result["records"][0]["evidence_url"])
        self.assertEqual(self.frappe.local.response_headers["Cache-Control"], "no-store")
        self.assertTrue(result["can_submit"])

    def test_read_expiry_indicators_use_dates_instead_of_yesterdays_stored_status(self):
        row = self.existing()
        for expiry, expected in (("2026-11-29", "Expired"), (TODAY, "Expiring Soon"),
                                 ("2027-03-01", "Valid")):
            with self.subTest(expiry=expiry):
                row.expiry_date = expiry
                row.validity_status = "Valid"
                record = self.api.get_my_qualifications()["records"][0]
                self.assertEqual(record["validity_status"], expected)

    def test_guest_cannot_read_submit_upload_or_download(self):
        self.frappe.session.user = "Guest"
        for action in (self.api.get_my_qualifications, self.submit,
                       lambda: self.api.upload_qualification_evidence("request-1234567890"),
                       lambda: self.api.download_my_qualification_evidence("ROW-1")):
            with self.subTest(action=action), self.assertRaises(PermissionError):
                action()
        self.employee.save.assert_not_called()

    def test_inactive_employee_can_view_but_not_submit(self):
        self.employee.status = "Left"
        self.assertFalse(self.api.get_my_qualifications()["can_submit"])
        with self.assertRaises(PermissionError):
            self.submit()

    def test_profile_reassignment_is_checked_on_locked_employee(self):
        self.employee.user_id = "someoneelse@example.test"
        with self.assertRaises(PermissionError):
            self.submit()
        self.employee.save.assert_not_called()

    def test_submit_appends_pending_row_and_links_owned_private_evidence(self):
        result = self.submit()
        self.assertTrue(result["created"])
        self.assertEqual(result["record"]["verification_status"], "Pending Verification")
        self.assertIsNone(result["record"]["verified_by"])
        self.assertIsNone(result["record"]["verified_on"])
        self.assertEqual(result["record"]["is_current"], 1)
        self.assertEqual(self.employee.bank_ac_no, "secret")
        self.assertEqual(self.upload.attached_to_doctype, "Employee")
        self.assertEqual(self.upload.attached_to_name, "EMP-001")
        self.frappe.get_doc.assert_any_call("Employee", "EMP-001", for_update=True)

    def test_submission_cannot_inject_parent_audit_or_current_fields(self):
        for field, value in (("employee", "OTHER"), ("verification_status", "Verified"),
                ("verified_by", "hr@example.test"), ("is_current", 0), ("renewal_of", "ROW-9")):
            with self.subTest(field=field), self.assertRaises(PermissionError):
                self.submit(**{field: value})
        self.employee.save.assert_not_called()

    def test_replayed_request_never_duplicates_or_mutates_saved_record(self):
        first = self.submit()
        second = self.submit(certificate_number="changed after lost response")
        self.assertFalse(second["created"])
        self.assertEqual(first["record"], second["record"])
        self.assertEqual(len(self.employee.qualifications), 1)
        self.employee.save.assert_called_once()

    def test_new_id_cannot_duplicate_pending_qualification(self):
        self.submit()
        with self.assertRaisesRegex(ValidationError, "awaiting verification"):
            self.submit(request_id="request-2345678901")
        self.assertEqual(len(self.employee.qualifications), 1)

    def test_pending_renewal_preserves_verified_record_then_independent_review_promotes_it(self):
        old = self.existing()
        pending = self.submit()["record"]
        self.assertEqual(old.is_current, 1)
        self.assertEqual(old.verification_status, "Verified")
        self.assertTrue(pending["pending_renewal"])
        self.assertEqual(pending["is_current"], 0)
        self.reviewer()
        new = self.employee.qualifications[-1]
        new.verification_status = "Verified"
        self.employee.save()
        self.assertEqual(old.is_current, 0)
        self.assertEqual(old.validity_status, "Superseded")
        self.assertEqual(new.is_current, 1)
        self.assertEqual(new.verified_by, "hr@example.test")
        self.assertEqual(old.verified_on, "2025-01-01 09:00:00")

    def test_generic_save_cannot_self_verify_even_for_hr_role_and_permission_bypass(self):
        self.submit()
        self.frappe.get_roles.return_value = ["HR Manager"]
        self.employee.qualifications[0].verification_status = "Verified"
        with self.assertRaises(PermissionError):
            self.employee.save(ignore_permissions=True)

    def test_reassigning_own_user_in_same_save_cannot_bypass_independent_review(self):
        self.submit()
        self.frappe.get_roles.return_value = ["HR Manager"]
        self.employee.user_id = "other@example.test"
        self.employee.qualifications[0].verification_status = "Verified"
        with self.assertRaises(PermissionError):
            self.employee.save()

    def test_reviewer_role_without_employee_write_permission_cannot_verify(self):
        self.submit()
        self.reviewer()
        self.frappe.has_permission.return_value = False
        self.employee.qualifications[0].verification_status = "Verified"
        with self.assertRaises(PermissionError):
            self.employee.save(ignore_permissions=True)

    def test_existing_audit_cannot_be_forged_and_evidence_change_needs_new_review(self):
        row = self.existing()
        row.verified_by = "forged@example.test"
        row.verified_on = "2026-11-30 09:00:00"
        self.employee.save()
        self.assertEqual(row.verified_by, "hr@example.test")
        self.assertEqual(row.verified_on, "2025-01-01 09:00:00")
        row.evidence = "/private/files/replacement.pdf"
        self.employee.save()
        self.assertEqual(row.verification_status, "Pending Verification")
        self.assertIsNone(row.verified_by)

    def test_stale_renewal_cannot_supersede_a_newer_current_qualification(self):
        old = self.existing()
        self.submit()
        old.is_current = 0
        self.previous_rows = copy.deepcopy(self.employee.qualifications)
        self.reviewer()
        self.employee.qualifications[-1].verification_status = "Verified"
        with self.assertRaisesRegex(ValidationError, "current qualification has changed"):
            self.employee.save()

    def test_foreign_public_or_already_linked_evidence_is_rejected(self):
        for changes in ({"owner": "other@example.test"}, {"is_private": 0},
                {"attached_to_doctype": "Employee", "attached_to_name": "OTHER"}):
            before = dict(self.upload)
            self.upload.update(changes)
            with self.subTest(changes=changes), self.assertRaises(PermissionError):
                self.submit()
            self.upload.clear()
            self.upload.update(before)
        self.employee.save.assert_not_called()

    def test_same_url_reupload_chooses_unlinked_file_instead_of_old_attached_alias(self):
        self.upload.attached_to_doctype = "Employee"
        self.upload.attached_to_name = "EMP-001"
        new = self.make_file()
        self.submit()
        self.assertEqual(new.attached_to_name, "EMP-001")
        self.assertEqual(new.attached_to_field, "qualifications")

    def test_invalid_dates_and_missing_evidence_are_rejected_before_save(self):
        for changes in ({"issue_date": "2026-02-30"}, {"issue_date": "2026-12-01"},
                {"expiry_date": "2025-01-01"}, {"evidence": ""}, {"qualification": "Unrelated Skill"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.submit(**changes)
        self.employee.save.assert_not_called()

    def test_expiry_defaults_follow_skill_validity(self):
        result = self.submit(expiry_date="")
        self.assertEqual(str(result["record"]["expiry_date"]), "2027-01-01")

    def test_upload_is_private_bounded_and_retry_idempotent(self):
        def send(content):
            self.frappe.request.files = {"file": SimpleNamespace(filename="certificate.pdf", stream=io.BytesIO(content))}
            return self.api.upload_qualification_evidence("request-1234567890")
        first = send(b"certificate bytes")
        second = send(b"certificate bytes")
        self.assertEqual(first, second)
        self.assertEqual(len(self.created_files), 1)
        self.assertEqual(self.created_files[0].is_private, 1)
        self.assertIsNone(self.created_files[0].attached_to_name)
        with self.assertRaises(ValidationError):
            send(b"x" * 1025)
        self.assertEqual(len(self.created_files), 1)

    def test_upload_extension_respects_site_policy(self):
        self.frappe.get_system_settings.return_value = "pdf\njpg"
        self.assertEqual(self.api.get_my_qualifications()["allowed_extensions"], ["jpg", "pdf"])
        for filename in ("../certificate.pdf", "certificate.svg", "certificate.png", "bad\n.pdf"):
            self.frappe.request.files = {"file": SimpleNamespace(filename=filename, stream=io.BytesIO(b"bytes"))}
            with self.subTest(filename=filename), self.assertRaises(ValidationError):
                self.api.upload_qualification_evidence("request-1234567890")
        self.assertFalse(self.created_files)

    def test_staff_uploaded_existing_evidence_is_downloaded_only_via_own_row(self):
        row = self.existing()
        self.upload.owner = "hr@example.test"
        self.upload.file_url = row.evidence
        self.upload.attached_to_doctype = "Employee"
        self.upload.attached_to_name = self.employee.name
        self.api.download_my_qualification_evidence(row.name)
        self.assertEqual(self.frappe.local.response.filecontent, b"%PDF-1.4 certificate")
        self.upload.get_content.assert_called_once_with(encodings=[])
        self.assertEqual(self.frappe.local.response.display_content_as, "attachment")
        with self.assertRaises(PermissionError):
            self.api.download_my_qualification_evidence("ROW-OTHER")
        self.upload.attached_to_name = "OTHER"
        with self.assertRaises(PermissionError):
            self.api.download_my_qualification_evidence(row.name)

    def test_referenced_file_metadata_and_content_are_immutable_but_initial_attach_is_allowed(self):
        original = copy.copy(self.upload)
        original.attached_to_doctype = "Employee"
        original.attached_to_name = "EMP-001"
        original.attached_to_field = "qualifications"
        self.evidence_guard._references = Mock(return_value=[AttrDict(parent="EMP-001")])
        for changes in ({"is_private": 0}, {"attached_to_name": "OTHER"}, {"content": b"changed"},
                {"file_url": "/private/files/elsewhere.pdf"}):
            file = AttrDict(original)
            file.update(changes)
            file.is_new = lambda: False
            file.get_doc_before_save = lambda: original
            with self.subTest(changes=changes), self.assertRaises(PermissionError):
                self.evidence_guard.validate_qualification_evidence_file(file)
        unlinked = AttrDict(original, attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        file = AttrDict(original)
        file.content = b""
        file.is_new = lambda: False
        file.get_doc_before_save = lambda: unlinked
        self.evidence_guard.validate_qualification_evidence_file(file)

    def test_evidence_mixin_blocks_overwrites_alias_inserts_and_deletion_before_core_file_hooks(self):
        calls = []

        class CoreFile(AttrDict):
            def before_insert(self):
                calls.append("insert")

            def save_file(self, *args, **kwargs):
                calls.append("write")

            def on_trash(self):
                calls.append("delete")

        class GuardedFile(self.evidence_guard.QualificationEvidenceFileMixin, CoreFile):
            pass

        self.evidence_guard._references = Mock(side_effect=lambda url: [AttrDict(parent="EMP-001")] if url else [])
        file = GuardedFile(file_url="/private/files/certificate.pdf")
        for action in (file.before_insert, lambda: file.save_file(content=b"forged", overwrite=True), file.on_trash):
            with self.subTest(action=action), self.assertRaises(PermissionError):
                action()
        self.assertFalse(calls)
        fresh = GuardedFile(file_url="")
        fresh.before_insert()
        fresh.save_file(content=b"new upload")
        self.assertEqual(calls, ["insert", "write"])


if __name__ == "__main__":
    unittest.main()
