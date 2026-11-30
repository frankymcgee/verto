"""Verify neutral fresh installs and preserve tenant choices during export sync."""

from unittest.mock import patch

import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.modules.utils import sync_customizations
from frappe.tests import IntegrationTestCase
from frappe.utils.fixtures import sync_fixtures


def assert_neutral_install_defaults():
    """Read-only assertions for CI immediately after a completely fresh install.

    Do not call this against the cached migration seed or an existing tenant:
    those installations are allowed to retain their previously chosen defaults.
    """
    recipient_field = frappe.get_meta("Project").get_field("timesheet_email_list")
    assert recipient_field, "Verto did not install the Project recipient field."
    assert not recipient_field.default, "A new site inherited a timesheet recipient."
    assert not frappe.new_doc("Project").get("timesheet_email_list"), (
        "A new Project inherited a timesheet recipient."
    )
    for doctype, legacy_value in (("Employee", "MSS"), ("Asset", "MSS-AS.####")):
        field = frappe.get_meta(doctype).get_field("naming_series")
        assert field, f"{doctype} is missing its standard naming-series field."
        assert legacy_value not in (field.options or "").splitlines(), (
            f"A new site inherited the legacy {doctype} naming series."
        )
        assert field.default != legacy_value, (
            f"A new site inherited the legacy {doctype} naming default."
        )
    return {"recipient_default": "unconfigured", "naming_series": "site-owned"}


class TestMarketplaceInstall(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_cache)
        savepoint = "marketplace_defaults_" + frappe.generate_hash(length=10)
        frappe.db.savepoint(savepoint)
        self.addCleanup(frappe.db.rollback, save_point=savepoint)

        # These tests change metadata only: the installed site's columns already
        # exist. Keep real fixture/customization writes transactional by isolating
        # their schema-update and explicit-commit side effects.
        self.enterContext(patch.object(frappe.db, "updatedb"))
        self.enterContext(patch.object(frappe.db, "commit"))
        self.enterContext(patch.dict(frappe.flags))

    def _assert_choices_survive_sync(self, employee_series, asset_series):
        recipient_default = "office@tenant.example"
        recipient_field = frappe.db.get_value(
            "Custom Field", {"dt": "Project", "fieldname": "timesheet_email_list"}, "name",
        )
        self.assertTrue(recipient_field)
        frappe.db.set_value(
            "Custom Field", recipient_field, "default", recipient_default, update_modified=False,
        )
        for doctype, series in (("Employee", employee_series), ("Asset", asset_series)):
            for property_name in ("options", "default"):
                make_property_setter(
                    doctype, "naming_series", property_name, series, "Text",
                    validate_fields_for_doctype=False,
                )

        project = frappe.get_doc({
            "doctype": "Project",
            "name": "Marketplace Test " + frappe.generate_hash(length=10),
            "project_name": "Synthetic marketplace migration test",
            "timesheet_email_list": "client@tenant.example",
            "status": "Open",
            "is_active": "Yes",
        })
        # Avoid project provisioning and unrelated mandatory operational fields;
        # the persisted recipient still exercises the actual database column.
        project.db_insert()

        for attempt in range(2):
            with self.subTest(sync=attempt + 1):
                sync_fixtures("verto")
                sync_customizations("verto")
                frappe.clear_cache()
                self.assertEqual(
                    frappe.get_meta("Project").get_field("timesheet_email_list").default,
                    recipient_default,
                )
                self.assertEqual(
                    frappe.db.get_value("Project", project.name, "timesheet_email_list"),
                    "client@tenant.example",
                )
                for doctype, series in (("Employee", employee_series), ("Asset", asset_series)):
                    field = frappe.get_meta(doctype).get_field("naming_series")
                    self.assertEqual(field.options, series)
                    self.assertEqual(field.default, series)

    def test_sync_preserves_another_sites_recipient_and_naming_defaults(self):
        self._assert_choices_survive_sync("TENANT-EMP-.####", "TENANT-ASSET-.####")

    def test_sync_preserves_existing_legacy_naming_choices(self):
        self._assert_choices_survive_sync("MSS", "MSS-AS.####")
