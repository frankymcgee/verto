from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from verto.api import planner_assets


class TestPlannerAssets(TestCase):
    def setUp(self):
        self.doc = SimpleNamespace(
            name="ALLOC-1", asset="UTE-1", company=None, status="Active",
            allocation_type="Booking", project="PROJ-1", task=None, site=None,
            start_date="2026-12-03", end_date="2026-12-05",
            get_doc_before_save=Mock(return_value=None),
        )
        self.asset = SimpleNamespace(check_permission=Mock())
        self.project = SimpleNamespace(company="Example", check_permission=Mock())
        self.enterContext(patch.object(frappe, "get_doc", side_effect=lambda doctype, name: (
            self.asset if doctype == "Asset" else self.project
        )))
        self.state = SimpleNamespace(company="Example", status="Submitted", docstatus=1)
        self.lookup = self.enterContext(patch.object(frappe.db, "get_value", side_effect=lambda doctype, *args, **kwargs: (
            self.state if doctype == "Asset" else None
        )))

    def test_same_asset_uses_locking_reads_and_includes_both_endpoints(self):
        planner_assets.validate_allocation(self.doc)
        self.asset.check_permission.assert_called_once_with("read")
        self.project.check_permission.assert_called_once_with("read")
        self.assertTrue(self.lookup.call_args_list[0].kwargs["for_update"])
        args, kwargs = self.lookup.call_args
        self.assertEqual(args[0], planner_assets.DOCTYPE)
        self.assertEqual(args[1], {
            "asset": "UTE-1", "name": ["!=", "ALLOC-1"], "status": "Active",
            "start_date": ["<=", "2026-12-05"], "end_date": [">=", "2026-12-03"],
        })
        self.assertTrue(kwargs["for_update"])

    def test_maintenance_and_bookings_share_the_same_conflict_guard(self):
        self.doc.allocation_type = "Maintenance"
        self.lookup.side_effect = [self.state, "EXISTING-ALLOCATION"]
        with self.assertRaises(frappe.ValidationError):
            planner_assets.validate_allocation(self.doc)

    def test_unavailable_asset_rejects_booking_but_allows_cancellation(self):
        self.state.status = "In Maintenance"
        with self.assertRaises(frappe.ValidationError):
            planner_assets.validate_allocation(self.doc)
        self.doc.status = "Cancelled"
        planner_assets.validate_allocation(self.doc)

    def test_project_must_belong_to_assets_company(self):
        self.project.company = "Different company"
        with self.assertRaises(frappe.ValidationError):
            planner_assets.validate_allocation(self.doc)

    def test_vehicle_conflict_checks_vehicle_link_even_when_name_is_shared_with_asset(self):
        self.doc.vehicle = self.doc.asset
        self.doc.asset = None
        self.lookup.side_effect = [self.state, "VEHICLE-ALLOCATION"]
        with self.assertRaises(frappe.ValidationError):
            planner_assets.validate_allocation(self.doc)
        asset_lookup, conflict_lookup = self.lookup.call_args_list
        self.assertEqual(asset_lookup.args[:2], ("Vehicle", "UTE-1"))
        self.assertEqual(conflict_lookup.args[1]["vehicle"], "UTE-1")
        self.assertNotIn("asset", conflict_lookup.args[1])

    def test_blank_vehicle_company_is_inferred_only_on_single_company_sites(self):
        self.doc.vehicle = "1ABC123"
        self.doc.asset = None
        self.state.company = None
        self.lookup.side_effect = [self.state, "Example", None]
        with patch.object(frappe.db, "count", return_value=1):
            planner_assets.validate_allocation(self.doc)
        self.assertEqual(self.doc.company, "Example")

        self.lookup.side_effect = [self.state]
        with patch.object(frappe.db, "count", return_value=2), self.assertRaises(frappe.ValidationError):
            planner_assets.validate_allocation(self.doc)

    def test_booking_without_project_keeps_dates_and_clears_task(self):
        self.doc.project = None
        self.doc.task = "OLD-TASK"
        planner_assets.validate_allocation(self.doc)
        self.assertIsNone(self.doc.task)
        self.project.check_permission.assert_not_called()
        self.assertEqual(self.lookup.call_args.args[1]["end_date"], [">=", "2026-12-03"])
