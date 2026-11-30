"""Exercise safety-form ownership through real v16 permissions and save paths."""

from unittest.mock import patch

import frappe
from frappe import client
from frappe.tests import IntegrationTestCase
from frappe.utils import today

from verto.api.mobile import documents


DOCTYPES = (
    "Hazard Identification",
    "Personal Fatigue Assessment",
    "Safety Identification Rectification",
)
REVIEWER_ROLES = ("System Manager", "WHS Advisor - Internal", "Lead HSE Advisor")
EXISTING_RIGHTS = ("create", "read", "write", "email", "export", "print", "report", "share")
EDIT_FIELDS = {
    "Hazard Identification": "detailed_description",
    "Personal Fatigue Assessment": "manual_full_name",
    "Safety Identification Rectification": "description_of_the_identification",
}


class TestMarketplaceSafetyPermissions(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_cache)
        self.suffix = frappe.generate_hash(length=10)
        self.author = self._user("author")
        self.other = self._user("other")
        self.project = f"Safety Permission Project {self.suffix}"
        # Only reference-data setup bypasses document validation. Every safety
        # document below is inserted/saved with the caller's real permissions.
        frappe.get_doc({
            "doctype": "Project", "name": self.project, "project_name": self.project,
            "status": "Open", "is_active": "Yes",
        }).db_insert()
        frappe.set_user(self.author)

    def _user(self, label, role=None):
        name = f"safety-permissions-{label}-{self.suffix}@example.test"
        with patch("frappe.core.doctype.user.user.throttle_user_creation"):
            frappe.get_doc({
                "doctype": "User", "email": name, "first_name": "Synthetic Safety User",
                "enabled": 1, "send_welcome_email": 0, "user_type": "System User",
                "roles": [{"role": role or "Desk User"}],
            }).insert(ignore_permissions=True)
        return name

    def _values(self, doctype):
        if doctype == "Personal Fatigue Assessment":
            return {"manual_full_name": "Synthetic Worker", "date": today(), "shift": "Day Shift"}
        values = {
            "link_project": self.project, "scope_or_wo": "Work Scope",
            "immediate_control_details": "Area isolated for this synthetic assessment.",
        }
        if doctype == "Hazard Identification":
            values.update({
                "brief_description": "Synthetic inspection observation",
                "detailed_description": "Synthetic inspection details.",
                "hazard_type": "Work Area",
            })
        else:
            values["description_of_the_identification"] = "Synthetic improvement observation."
        return values

    def _insert(self, doctype, **changes):
        return frappe.get_doc({"doctype": doctype, **self._values(doctype), **changes}).insert()

    def _pair(self, doctype):
        frappe.set_user(self.author)
        own = self._insert(doctype)
        frappe.set_user(self.other)
        other = self._insert(doctype)
        frappe.set_user(self.author)
        return own, other

    def _assert_unchanged(self, doc):
        fieldname = EDIT_FIELDS[doc.doctype]
        persisted = frappe.db.get_value(doc.doctype, doc.name, ["owner", fieldname], as_dict=True)
        self.assertEqual(persisted.owner, doc.owner)
        self.assertEqual(persisted[fieldname], doc.get(fieldname))

    def _enable_mobile_forms(self):
        frappe.set_user("Administrator")
        settings = frappe.get_single("Verto Mobile Settings")
        for doctype in DOCTYPES:
            # Configure real allow-list rows without invoking unrelated settings
            # provisioning hooks; no endpoint or permission function is mocked.
            settings.append("generic_forms", {
                "doc_type": doctype, "label": doctype, "enabled": 1,
            }).db_insert()
        frappe.clear_document_cache("Verto Mobile Settings", "Verto Mobile Settings")
        frappe.set_user(self.author)

    def test_installed_permissions_scope_all_and_retain_each_reviewer(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                permissions = frappe.get_meta(doctype).permissions
                all_rows = [row for row in permissions if row.role == "All"]
                self.assertEqual(len(all_rows), 1)
                self.assertEqual(all_rows[0].if_owner, 1)
                for right in EXISTING_RIGHTS:
                    self.assertEqual(all_rows[0].get(right), 1, right)
                for role in REVIEWER_ROLES:
                    rows = [row for row in permissions if row.role == role]
                    self.assertEqual(len(rows), 1, role)
                    self.assertFalse(rows[0].if_owner, role)
                    for right in EXISTING_RIGHTS:
                        self.assertEqual(rows[0].get(right), 1, (role, right))
                    self.assertEqual(bool(rows[0].delete), role == "System Manager")

    def test_ordinary_users_create_list_read_and_update_own_records(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                own, other = self._pair(doctype)
                self.assertEqual(own.owner, self.author)
                self.assertTrue(frappe.has_permission(doctype, "create"))
                self.assertTrue(frappe.has_permission(doctype, "read", doc=own.name))
                self.assertTrue(frappe.has_permission(doctype, "write", doc=own.name))
                self.assertEqual(client.get(doctype, own.name)["name"], own.name)
                names = frappe.get_list(
                    doctype, filters={"name": ["in", [own.name, other.name]]},
                    pluck="name", limit_page_length=0,
                )
                self.assertEqual(set(names), {own.name})
                fieldname = EDIT_FIELDS[doctype]
                client.set_value(doctype, own.name, fieldname, "Author updated this assessment.")
                own.reload()
                self.assertEqual(own.get(fieldname), "Author updated this assessment.")
                self.assertEqual(own.owner, self.author)

    def test_other_authors_cannot_read_or_update_a_record(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                _, other = self._pair(doctype)
                self.assertFalse(frappe.has_permission(doctype, "read", doc=other.name))
                self.assertFalse(frappe.has_permission(doctype, "write", doc=other.name))
                with self.assertRaises(frappe.PermissionError):
                    client.get(doctype, other.name)
                with self.assertRaises(frappe.PermissionError):
                    client.set_value(doctype, other.name, EDIT_FIELDS[doctype], "Unauthorised update")
                self._assert_unchanged(other)

    def test_explicit_reviewers_keep_cross_owner_read_write_and_create(self):
        frappe.set_user("Administrator")
        reviewers = [(role, self._user(f"reviewer-{index}", role)) for index, role in enumerate(REVIEWER_ROLES)]
        for doctype in DOCTYPES:
            own, other = self._pair(doctype)
            for role, user in reviewers:
                with self.subTest(doctype=doctype, role=role):
                    frappe.set_user(user)
                    names = frappe.get_list(
                        doctype, filters={"name": ["in", [own.name, other.name]]},
                        pluck="name", limit_page_length=0,
                    )
                    self.assertEqual(set(names), {own.name, other.name})
                    self.assertEqual(client.get(doctype, own.name)["owner"], self.author)
                    client.set_value(doctype, own.name, EDIT_FIELDS[doctype], f"Reviewed by {role}")
                    self.assertEqual(frappe.db.get_value(doctype, own.name, "owner"), self.author)
                    self.assertEqual(self._insert(doctype).owner, user)

    def test_generic_save_cannot_claim_another_authors_record(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                _, other = self._pair(doctype)
                payload = other.as_dict()
                payload.update(owner=self.author)
                payload[EDIT_FIELDS[doctype]] = "Forged owner update"
                with self.assertRaises(frappe.PermissionError):
                    client.save(payload)
                self._assert_unchanged(other)

    def test_dictionary_set_value_cannot_claim_another_authors_record(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                _, other = self._pair(doctype)
                with self.assertRaises(frappe.PermissionError):
                    client.set_value(doctype, other.name, {
                        "owner": self.author, EDIT_FIELDS[doctype]: "Forged owner update",
                    })
                self._assert_unchanged(other)

    def test_normal_creation_uses_the_caller_despite_a_supplied_owner(self):
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                created = client.insert({
                    "doctype": doctype, **self._values(doctype), "owner": self.other,
                })
                self.assertEqual(created["owner"], self.author)
                self.assertEqual(frappe.db.get_value(doctype, created["name"], "owner"), self.author)

    def test_mobile_create_and_edit_preserve_owner_and_deny_other_authors(self):
        self._enable_mobile_forms()
        for doctype in DOCTYPES:
            with self.subTest(doctype=doctype):
                frappe.set_user(self.author)
                self.assertEqual(documents.get_form_schema(doctype)["doctype"], doctype)
                created = documents.create_mobile_doc(doctype, {
                    **self._values(doctype), "owner": self.other,
                })
                name = created["name"]
                editable = documents.get_mobile_doc_for_edit(doctype, name)
                self.assertTrue(editable["can_write"])
                documents.update_mobile_doc(doctype, name, {
                    "owner": self.other, EDIT_FIELDS[doctype]: "Updated from mobile",
                })
                saved = frappe.get_doc(doctype, name)
                self.assertEqual(saved.owner, self.author)
                self.assertEqual(saved.get(EDIT_FIELDS[doctype]), "Updated from mobile")
                frappe.set_user(self.other)
                with self.assertRaises(frappe.PermissionError):
                    documents.get_mobile_doc_for_edit(doctype, name)
                with self.assertRaises(frappe.PermissionError):
                    documents.update_mobile_doc(doctype, name, {
                        "owner": self.other, EDIT_FIELDS[doctype]: "Unauthorised mobile update",
                    })
                self._assert_unchanged(saved)

    def test_fatigue_subject_does_not_transfer_record_ownership(self):
        frappe.set_user("Administrator")
        employee_name = f"SAFETY-EMP-{self.suffix}"
        frappe.get_doc({
            "doctype": "Employee", "name": employee_name, "employee": employee_name,
            "employee_name": "Synthetic Assessment Subject", "first_name": "Synthetic",
            "status": "Active", "user_id": self.other,
        }).db_insert()
        frappe.set_user(self.author)
        doc = self._insert("Personal Fatigue Assessment", employee_id=employee_name)
        self.assertEqual(doc.owner, self.author)
        self.assertEqual(doc.employee_id, employee_name)
        frappe.set_user(self.other)
        self.assertFalse(frappe.has_permission(doc.doctype, "read", doc=doc.name))
