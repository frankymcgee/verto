"""Exercise mobile credential ownership and review against real v16 documents."""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today
from reportlab.pdfgen import canvas
from werkzeug.datastructures import FileStorage, MultiDict

from verto.api.mobile import qualifications as api


class TestMobileQualificationsIntegration(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, self.previous_user)
        self.suffix = frappe.generate_hash(length=10)
        self.worker = self._user("worker")
        self.other_worker = self._user("other-worker")
        self.reviewer = self._user("reviewer", "HR User")
        self.company = frappe.db.get_value("Company", {}, "name")
        if not self.company:
            company = frappe.get_doc({
                "doctype": "Company", "name": f"Credential Test {self.suffix}",
                "company_name": f"Credential Test {self.suffix}",
                "abbr": self.suffix[:5], "default_currency": "AUD", "country": "Australia",
            })
            company.db_insert()
            self.company = company.name
        gender = frappe.db.get_value("Gender", {}, "name")
        if not gender:
            gender = frappe.get_doc({"doctype": "Gender", "gender": "Credential Test"}).insert().name
        self.employee = self._employee(self.worker, gender)
        self.other_employee = self._employee(self.other_worker, gender)
        self.skill = self._skill("Certification", requires_evidence=1)
        self.competency = self._skill("Competency", requires_evidence=0, has_expiry=0)
        # Only upload extension settings are controlled. File documents, roles,
        # parent hooks, ownership checks, and saved rows use real Frappe code.
        settings = frappe.get_system_settings
        self.enterContext(patch.object(frappe, "get_system_settings", side_effect=lambda key=None:
            "PDF\nPNG\nJPG\nJPEG\nWEBP" if key == "allowed_file_extensions" else settings(key)))
        self.pdf = self._pdf()
        frappe.set_user(self.worker)

    def _user(self, label, role=None):
        name = f"credentials-{label}-{self.suffix}@example.test"
        with patch("frappe.core.doctype.user.user.throttle_user_creation"):
            frappe.get_doc({
                "doctype": "User", "email": name, "first_name": "Credential Test",
                "enabled": 1, "send_welcome_email": 0, "user_type": "System User",
                "roles": [{"role": role}] if role else [],
            }).insert(ignore_permissions=True)
        return name

    def _employee(self, user, gender):
        name = "QUAL-EMP-" + frappe.generate_hash(length=10)
        # Supply a complete synthetic parent without invoking company setup or
        # HR naming counters; submissions then run the normal Employee save.
        series = frappe.get_meta("Employee").get_field("naming_series").options.splitlines()[0]
        employee = frappe.get_doc({
            "doctype": "Employee", "name": name, "employee": name,
            "employee_number": name, "naming_series": series, "first_name": "Credential",
            "last_name": name, "employee_name": f"Credential {name}", "user_id": user,
            "status": "Active", "company": self.company, "gender": gender,
            "date_of_birth": "1990-01-01", "date_of_joining": "2020-01-01",
            "create_user_permission": 0,
        })
        employee.db_insert()
        # ERPNext removes the Employee role from an unlinked user. Add it after
        # inserting the fixture so permission assertions use the real role.
        frappe.get_doc("User", user).add_roles("Employee")
        return employee.name

    def _skill(self, category, requires_evidence, has_expiry=1):
        return frappe.get_doc({
            "doctype": "Skill", "skill_name": f"Mobile {category} {self.suffix}",
            "is_qualification": 1, "qualification_category": category,
            "requires_evidence": requires_evidence, "has_expiry": has_expiry,
            "default_validity_months": 12, "expiry_warning_days": 60,
        }).insert().name

    def _pdf(self):
        content = BytesIO()
        document = canvas.Canvas(content)
        document.drawString(72, 760, "Synthetic qualification evidence " + self.suffix)
        document.save()
        return content.getvalue()

    def _upload(self, *, request_id=None, content=None):
        request_id = request_id or str(uuid4())
        request = SimpleNamespace(files=MultiDict({"file": FileStorage(
            stream=BytesIO(content if content is not None else self.pdf),
            filename="certificate.pdf", content_type="application/pdf",
        )}))
        with patch.object(frappe, "request", request, create=True):
            return api.upload_qualification_evidence(request_id, file_name="certificate.pdf")

    def _values(self, **changes):
        values = {
            "qualification": self.skill, "certificate_number": "CERT-001",
            "issuing_authority": "Synthetic Training Provider", "issue_date": add_days(today(), -365),
            "expiry_date": add_days(today(), 30), "does_not_expire": 0, "notes": "Initial certificate",
        }
        values.update(changes)
        for field in ("issue_date", "expiry_date"):
            if values.get(field):
                values[field] = str(values[field])
        return values

    def _submit(self, *, request_id=None, **changes):
        values = self._values(**changes)
        if values.get("qualification") == self.skill and "evidence" not in values:
            values["evidence"] = self._upload()["file_url"]
        result = api.submit_qualification(values, request_id or str(uuid4()))
        return result, values

    def _employee_row(self, row_name, employee=None):
        document = frappe.get_doc("Employee", employee or self.employee)
        return document, next(row for row in document.qualifications if row.name == row_name)

    def _verify(self, row_name):
        frappe.set_user(self.reviewer)
        document, row = self._employee_row(row_name)
        self.assertTrue(frappe.has_permission("Employee", "write", doc=document))
        row.verification_status = "Verified"
        # The audit must be assigned by the server, never accepted from a caller.
        row.verified_by = "Administrator"
        row.verified_on = "2000-01-01 00:00:00"
        document.save()
        document.reload()
        return next(row for row in document.qualifications if row.name == row_name)

    def test_self_service_uses_existing_tables_without_employee_write_or_skill_permissions(self):
        self.assertFalse(frappe.has_permission("Employee", "write", doc=self.employee))
        self.assertFalse(frappe.has_permission("Skill", "read"))
        first, _ = self._submit()
        api.submit_qualification({"qualification": self.competency}, str(uuid4()))
        frappe.set_user(self.other_worker)
        foreign = api.submit_qualification({"qualification": self.competency}, str(uuid4()))

        frappe.set_user(self.worker)
        data = api.get_my_qualifications()
        self.assertEqual(data["employee"]["name"], self.employee)
        self.assertTrue(data["can_submit"])
        records = {row["name"]: row for row in data["records"]}
        self.assertEqual(len(records), 2)
        self.assertIn(first["record"]["name"], records)
        self.assertNotIn(foreign["record"]["name"], records)
        self.assertEqual({row["qualification_category"] for row in records.values()}, {"Certification", "Competency"})
        self.assertTrue({self.skill, self.competency}.issubset({option["name"] for option in data["options"]}))
        self.assertEqual(records[first["record"]["name"]]["verification_status"], "Pending Verification")
        self.assertEqual(records[first["record"]["name"]]["validity_status"], "Expiring Soon")
        self.assertEqual(records[first["record"]["name"]]["days_until_expiry"], 30)
        self.assertEqual(frappe.local.response_headers["Cache-Control"], "no-store")

    def test_submission_is_pending_and_cannot_include_employee_or_verification_fields(self):
        result, values = self._submit()
        _, row = self._employee_row(result["record"]["name"])
        self.assertEqual(row.verification_status, "Pending Verification")
        self.assertFalse(row.verified_by)
        self.assertFalse(row.verified_on)
        for field, value in (
            ("employee", self.other_employee), ("verification_status", "Verified"),
            ("verified_by", self.reviewer), ("is_current", 0),
        ):
            with self.subTest(field=field), self.assertRaises(frappe.PermissionError):
                api.submit_qualification(dict(values, **{field: value}), str(uuid4()))
        self.assertEqual(frappe.db.count("Employee Qualification Item", {"parent": self.employee}), 1)
        self.assertEqual(frappe.db.count("Employee Qualification Item", {"parent": self.other_employee}), 0)

    def test_upload_and_submission_retries_do_not_duplicate_files_or_rows(self):
        request_id = str(uuid4())
        upload = self._upload(request_id=request_id)
        self.assertEqual(self._upload(request_id=request_id)["name"], upload["name"])
        values = self._values(evidence=upload["file_url"])
        first = api.submit_qualification(values, request_id)
        replay = api.submit_qualification(values, request_id)
        self.assertTrue(first["created"])
        self.assertFalse(replay["created"])
        self.assertEqual(first["record"]["name"], replay["record"]["name"])
        self.assertEqual(frappe.db.count("Employee Qualification Item", {"parent": self.employee}), 1)
        self.assertEqual(frappe.db.count("File", {
            "owner": self.worker, "attached_to_doctype": "Employee", "attached_to_name": self.employee,
        }), 1)
        self._verify(first["record"]["name"])
        frappe.set_user(self.worker)
        replay = api.submit_qualification(values, request_id)
        self.assertFalse(replay["created"])
        self.assertEqual(replay["record"]["verification_status"], "Verified")

    def test_private_evidence_is_available_to_its_employee_and_authorised_reviewer(self):
        result, values = self._submit()
        row_name = result["record"]["name"]
        file_name = frappe.db.get_value("File", {
            "file_url": values["evidence"], "attached_to_name": self.employee,
        })
        uploaded = frappe.get_doc("File", file_name)
        self.assertEqual(uploaded.attached_to_doctype, "Employee")
        self.assertEqual(uploaded.attached_to_field, "qualifications")
        self.assertTrue(uploaded.is_private)
        self.assertTrue(uploaded.file_url.startswith("/private/files/"))
        api.download_my_qualification_evidence(row_name)
        self.assertEqual(frappe.local.response.filecontent, self.pdf)
        self.assertEqual(frappe.local.response.display_content_as, "attachment")
        self.assertTrue(frappe.has_permission("File", "read", doc=file_name, user=self.reviewer))

        frappe.set_user(self.other_worker)
        with self.assertRaises(frappe.PermissionError):
            api.download_my_qualification_evidence(row_name)
        frappe.set_user("Guest")
        self.assertFalse(frappe.has_permission("File", "read", doc=file_name))
        with self.assertRaises(frappe.PermissionError):
            api.download_my_qualification_evidence(row_name)

    def test_staff_uploaded_evidence_remains_available_without_owning_the_file(self):
        frappe.set_user(self.reviewer)
        file = frappe.get_doc({
            "doctype": "File", "file_name": "staff-certificate.pdf", "content": self.pdf,
            "is_private": 1, "attached_to_doctype": "Employee", "attached_to_name": self.employee,
            "attached_to_field": "qualifications",
        }).insert()
        document = frappe.get_doc("Employee", self.employee)
        row = document.append("qualifications", {
            **self._values(evidence=file.file_url), "verification_status": "Pending Verification", "is_current": 1,
        })
        document.save()
        self.assertEqual(file.owner, self.reviewer)
        frappe.set_user(self.worker)
        api.download_my_qualification_evidence(row.name)
        self.assertEqual(frappe.local.response.filecontent, self.pdf)

    def test_foreign_or_malformed_evidence_links_cannot_disclose_another_employee_file(self):
        uploaded = self._upload()
        frappe.set_user(self.other_worker)
        with self.assertRaises(frappe.PermissionError):
            api.submit_qualification(self._values(evidence=uploaded["file_url"]), str(uuid4()))
        other_result = api.submit_qualification({"qualification": self.competency}, str(uuid4()))
        # Model a malformed historic link inserted outside the mobile API.
        frappe.db.set_value("Employee Qualification Item", other_result["record"]["name"], "evidence", uploaded["file_url"])
        with self.assertRaises(frappe.PermissionError):
            api.download_my_qualification_evidence(other_result["record"]["name"])

    def test_employee_document_writer_cannot_verify_via_a_regular_employee_save(self):
        result, _ = self._submit()
        frappe.set_user("Administrator")
        frappe.share.add("Employee", self.employee, user=self.worker, read=1, write=1)
        frappe.set_user(self.worker)
        document, row = self._employee_row(result["record"]["name"])
        self.assertTrue(frappe.has_permission("Employee", "write", doc=document))
        row.verification_status = "Verified"
        with self.assertRaises(frappe.PermissionError):
            document.save()
        _, stored = self._employee_row(row.name)
        self.assertEqual(stored.verification_status, "Pending Verification")
        self.assertFalse(stored.verified_by)

    def test_independent_reviewer_verifies_and_server_audit_cannot_be_forged(self):
        result, _ = self._submit()
        row = self._verify(result["record"]["name"])
        self.assertEqual(row.verification_status, "Verified")
        self.assertEqual(row.verified_by, self.reviewer)
        self.assertEqual(getdate(row.verified_on), getdate(today()))
        original_audit = (row.verified_by, row.verified_on)
        document, row = self._employee_row(row.name)
        row.verified_by = "Administrator"
        row.verified_on = "2000-01-01 00:00:00"
        document.save()
        _, stored = self._employee_row(row.name)
        self.assertEqual((stored.verified_by, stored.verified_on), original_audit)

    def test_hr_role_does_not_enable_self_verification(self):
        result, _ = self._submit()
        frappe.set_user("Administrator")
        frappe.get_doc("User", self.worker).add_roles("HR User")
        frappe.set_user(self.worker)
        document, row = self._employee_row(result["record"]["name"])
        self.assertTrue(frappe.has_permission("Employee", "write", doc=document))
        row.verification_status = "Verified"
        with self.assertRaises(frappe.PermissionError):
            document.save()
        document.reload()
        document.user_id = self.reviewer
        row = next(row for row in document.qualifications if row.name == result["record"]["name"])
        row.verification_status = "Verified"
        with self.assertRaises(frappe.PermissionError):
            document.save()
        self.assertEqual(frappe.db.get_value("Employee", self.employee, "user_id"), self.worker)

    def test_pending_renewal_keeps_verified_current_row_until_independent_review(self):
        initial, _ = self._submit()
        self._verify(initial["record"]["name"])
        frappe.set_user(self.worker)
        # Reusing the same file bytes exercises Frappe's physical-file dedupe:
        # the new unlinked File must be selected, not its already attached peer.
        renewal, _ = self._submit(certificate_number="CERT-002", expiry_date=add_days(today(), 395))
        self.assertTrue(renewal["record"]["pending_renewal"])
        self.assertEqual(renewal["record"]["verification_status"], "Pending Verification")
        _, old_row = self._employee_row(initial["record"]["name"])
        _, new_row = self._employee_row(renewal["record"]["name"])
        self.assertTrue(old_row.is_current)
        self.assertEqual(old_row.verification_status, "Verified")
        self.assertFalse(new_row.is_current)
        self.assertEqual(new_row.renewal_of, old_row.name)
        self._verify(new_row.name)
        _, old_row = self._employee_row(old_row.name)
        _, new_row = self._employee_row(new_row.name)
        self.assertFalse(old_row.is_current)
        self.assertEqual(old_row.validity_status, "Superseded")
        self.assertTrue(new_row.is_current)
        self.assertEqual(new_row.verification_status, "Verified")

    def test_file_owner_cannot_change_or_delete_evidence_after_review(self):
        result, values = self._submit()
        self._verify(result["record"]["name"])
        frappe.set_user(self.worker)
        file_name = frappe.db.get_value("File", {
            "file_url": values["evidence"], "attached_to_name": self.employee,
        })
        # Core File permissions grant owners write/delete, so the guard must
        # run in the actual File lifecycle, beyond the mobile upload endpoint.
        self.assertTrue(frappe.has_permission("File", "write", doc=file_name))
        self.assertTrue(frappe.has_permission("File", "delete", doc=file_name))
        for changes in (
            {"is_private": 0},
            {"attached_to_doctype": None, "attached_to_name": None, "attached_to_field": None},
            {"attached_to_name": self.other_employee},
            {"file_url": "/private/files/replaced.pdf"},
            {"content": b"Replacement certificate content"},
        ):
            with self.subTest(changes=changes):
                file = frappe.get_doc("File", file_name)
                file.update(changes)
                with self.assertRaises(frappe.PermissionError):
                    file.save()
        file = frappe.get_doc("File", file_name)
        with self.assertRaises(frappe.PermissionError):
            file.save_file(content=b"Replacement certificate content", overwrite=True)
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc("File", file_name)
        stored = frappe.get_doc("File", file_name)
        self.assertEqual(stored.get_content(encodings=[]), self.pdf)
        self.assertTrue(stored.is_private)
        self.assertEqual(stored.attached_to_name, self.employee)
        _, row = self._employee_row(result["record"]["name"])
        self.assertEqual(row.verification_status, "Verified")

    def test_reviewed_evidence_cannot_be_overwritten_using_an_alias_file(self):
        result, values = self._submit()
        self._verify(result["record"]["name"])
        frappe.set_user(self.worker)
        alias = frappe.get_doc({
            "doctype": "File", "file_name": "forged-copy.pdf", "file_url": values["evidence"],
            "content": b"Different certificate content", "is_private": 1,
        })
        with self.assertRaises(frappe.PermissionError):
            alias.insert(ignore_permissions=True)
        api.download_my_qualification_evidence(result["record"]["name"])
        self.assertEqual(frappe.local.response.filecontent, self.pdf)

    def test_reviewer_can_replace_evidence_but_the_qualification_requires_review_again(self):
        result, _ = self._submit()
        self._verify(result["record"]["name"])
        new_content = self.pdf + b"\n% Updated certificate evidence\n"
        replacement = frappe.get_doc({
            "doctype": "File", "file_name": "updated-certificate.pdf", "content": new_content,
            "is_private": 1, "attached_to_doctype": "Employee", "attached_to_name": self.employee,
            "attached_to_field": "qualifications",
        }).insert()
        document, row = self._employee_row(result["record"]["name"])
        row.evidence = replacement.file_url
        document.save()
        _, stored = self._employee_row(row.name)
        self.assertEqual(stored.verification_status, "Pending Verification")
        self.assertFalse(stored.verified_by)
        self.assertFalse(stored.verified_on)
        frappe.set_user(self.worker)
        api.download_my_qualification_evidence(row.name)
        self.assertEqual(frappe.local.response.filecontent, new_content)

    def test_unlinked_and_inactive_users_cannot_submit_and_guests_cannot_read(self):
        frappe.set_user(self.reviewer)
        self.assertIsNone(api.get_my_qualifications()["employee"])
        with self.assertRaises(frappe.PermissionError):
            api.submit_qualification({"qualification": self.competency}, str(uuid4()))
        frappe.db.set_value("Employee", self.employee, "status", "Inactive")
        frappe.set_user(self.worker)
        self.assertFalse(api.get_my_qualifications()["can_submit"])
        with self.assertRaises(frappe.PermissionError):
            api.submit_qualification({"qualification": self.competency}, str(uuid4()))
        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            api.get_my_qualifications()
