"""Exercise real Task map row permissions with and without caller filters."""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from verto.geo.utils import verto_get_coords


class TestMarketplaceGeoPermissions(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_cache)
        self.suffix = frappe.generate_hash(length=10)
        self.user = f"marketplace-map-{self.suffix}@example.test"
        with patch("frappe.core.doctype.user.user.throttle_user_creation"):
            frappe.get_doc({
                "doctype": "User", "email": self.user, "first_name": "Synthetic Map Reader",
                "enabled": 1, "send_welcome_email": 0, "user_type": "System User",
                "roles": [{"role": "Projects User"}],
            }).insert(ignore_permissions=True)

        allowed_project = self._project("Allowed")
        restricted_project = self._project("Restricted")
        self.allowed_tasks = {self._task(allowed_project, index) for index in range(25)}
        self.restricted_task = self._task(restricted_project, "restricted")
        frappe.get_doc({
            "doctype": "User Permission", "user": self.user,
            "allow": "Project", "for_value": allowed_project,
            "apply_to_all_doctypes": 0, "applicable_for": "Task",
        }).insert(ignore_permissions=True)
        frappe.clear_cache(user=self.user)
        frappe.set_user(self.user)

    def _project(self, label):
        name = f"Marketplace Map {label} {self.suffix}"
        frappe.get_doc({
            "doctype": "Project", "name": name, "project_name": name,
            "status": "Open", "is_active": "Yes",
        }).db_insert()
        return name

    def _task(self, project, index):
        name = f"Marketplace Map Task {self.suffix} {index}"
        frappe.get_doc({
            "doctype": "Task", "name": name, "subject": name,
            "project": project, "status": "Open", "is_group": 0,
            "location": json.dumps({
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature", "properties": {},
                    "geometry": {"type": "Point", "coordinates": [115.8, -31.9]},
                }],
            }),
        }).db_insert()
        return name

    def test_project_restrictions_apply_to_empty_and_supplied_map_filters(self):
        self.assertTrue(frappe.has_permission("Task", "read"))
        fixture_names = sorted(self.allowed_tasks | {self.restricted_task})
        readable = set(frappe.get_list(
            "Task", filters={"name": ["in", fixture_names]}, pluck="name", limit_page_length=0,
        ))
        self.assertEqual(readable, self.allowed_tasks, "The real user-permission fixture must restrict rows.")

        for filters in (None, [], {}, "[]", {"name": ["in", fixture_names]}):
            with self.subTest(filters=filters):
                result = verto_get_coords("Task", filters, "location_field")
                names = {feature["properties"]["name"] for feature in result["features"]}
                self.assertTrue(self.allowed_tasks.issubset(names), "Do not truncate readable map markers.")
                self.assertNotIn(self.restricted_task, names)
