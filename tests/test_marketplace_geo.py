"""Map exports keep row permissions, complete marker sets and existing filters."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class AttributeDict(dict):
    __getattr__ = dict.get


class TestMarketplaceGeo(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe.whitelist = lambda **kwargs: lambda function: function
        self.frappe._ = lambda message: message
        self.frappe.PermissionError = PermissionError
        self.frappe.ValidationError = ValueError
        self.frappe.has_permission = Mock(return_value=True)
        self.frappe.parse_json = json.loads
        self.frappe.throw = self.throw
        self.frappe.db = SimpleNamespace(
            InternalError=RuntimeError,
            sql=Mock(side_effect=AssertionError("Maps must not bypass list permissions with SQL")),
        )
        self.frappe.get_all = Mock(side_effect=AssertionError("Maps must not bypass row permissions"))
        self.frappe.get_list = Mock(side_effect=self.permitted_rows)
        self.enterContext(patch.dict("sys.modules", {"frappe": self.frappe}))
        spec = importlib.util.spec_from_file_location(
            "marketplace_geo", Path(__file__).parents[1] / "verto/geo/utils.py",
        )
        self.geo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.geo)

        self.rows = [self.row(index) for index in range(30)]

    @staticmethod
    def throw(message, exception=ValueError):
        raise exception(message)

    @staticmethod
    def row(index):
        return AttributeDict(
            name=f"VISIBLE-{index}", subject=f"Task {index}",
            parent_task_name="Parent task", project_scope_name="Permitted scope",
            responsible_contractor="Permitted contractor", latitude=-31.9, longitude=115.8,
            location=json.dumps({
                "type": "FeatureCollection",
                "features": [{
                    "type": "Feature", "properties": {"label": "Retained label"},
                    "geometry": {"type": "Point", "coordinates": [115.8, -31.9]},
                }],
            }),
        )

    def permitted_rows(self, doctype, *, fields, filters=None, limit_page_length=20, **kwargs):
        self.assertEqual(doctype, "Task")
        self.assertNotIn("ignore_permissions", kwargs)
        self.assertEqual(len(fields), len(set(fields)))
        self.assertTrue(all(field == field.strip() for field in fields))
        # Frappe's list API supplies only readable rows. Honour its default page
        # size here so a missing unlimited-page option loses markers in the test.
        rows = self.rows if not limit_page_length else self.rows[:limit_page_length]
        return [AttributeDict({field: row[field] for field in fields}) for row in rows]

    def test_both_map_types_use_permitted_rows_without_truncating_the_map(self):
        for map_type in ("location_field", "coordinates"):
            for filters in (None, {}, [], "{}", "[]", {"status": "Open"}):
                with self.subTest(map_type=map_type, filters=filters):
                    result = self.geo.verto_get_coords("Task", filters, map_type)
                    self.assertEqual(result["type"], "FeatureCollection")
                    self.assertEqual(len(result["features"]), 30)
                    self.assertEqual(
                        {feature["properties"]["name"] for feature in result["features"]},
                        {row.name for row in self.rows},
                    )
                    first = result["features"][0]
                    self.assertEqual(first["geometry"]["coordinates"], [115.8, -31.9])
                    self.assertEqual(first["properties"]["subject"], "Task 0")
                    self.assertEqual(first["properties"]["parent_task_name"], "Parent task")
                    self.assertEqual(first["properties"]["project_scope_name"], "Permitted scope")
                    self.assertEqual(first["properties"]["responsible_contractor"], "Permitted contractor")
                    if map_type == "location_field":
                        self.assertEqual(first["properties"]["label"], "Retained label")
        self.frappe.get_all.assert_not_called()
        self.frappe.db.sql.assert_not_called()

    def test_filters_reach_the_permission_aware_query_without_sql_interpolation(self):
        cases = (
            ({"subject": "quoted ' task", "status": "!Cancelled"},
             {"subject": "quoted ' task", "status": ["!=", "Cancelled"]}),
            ('[["Task", "project", "=", "PROJECT-1"]]', [["Task", "project", "=", "PROJECT-1"]]),
            ({"name": ["in", ["TASK-1", "TASK-2"]]}, {"name": ["in", ["TASK-1", "TASK-2"]]}),
        )
        for raw, expected in cases:
            for map_type in ("location_field", "coordinates"):
                with self.subTest(filters=raw, map_type=map_type):
                    self.geo.verto_get_coords("Task", raw, map_type)
                    self.assertEqual(self.frappe.get_list.call_args.kwargs["filters"], expected)

    def test_missing_read_permission_stops_before_querying_any_markers(self):
        self.frappe.has_permission.return_value = False
        for map_type in ("location_field", "coordinates"):
            with self.subTest(map_type=map_type), self.assertRaises(PermissionError):
                self.geo.verto_get_coords("Task", [], map_type)
        self.frappe.get_list.assert_not_called()
        self.frappe.get_all.assert_not_called()
        self.frappe.db.sql.assert_not_called()

    def test_invalid_filter_payloads_fail_before_querying(self):
        for filters in (1, True, '"raw condition"', "{invalid"):
            with self.subTest(filters=filters), self.assertRaises(ValueError):
                self.geo.verto_get_coords("Task", filters, "coordinates")
        self.frappe.get_list.assert_not_called()


if __name__ == "__main__":
    unittest.main()
