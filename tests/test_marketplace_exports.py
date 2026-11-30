"""Keep install exports free of tenant-owned recipients and naming series."""

import json
from pathlib import Path
import unittest


APP = Path(__file__).resolve().parents[1] / "verto"


def exported_rows(key):
    for path in (APP / "fixtures").glob("*.json"):
        rows = json.loads(path.read_text())
        if isinstance(rows, list):
            doctype = {"custom_fields": "Custom Field", "property_setters": "Property Setter"}[key]
            for row in rows:
                if row.get("doctype") == doctype:
                    yield path, row
    for path in APP.glob("*/custom/*.json"):
        for row in json.loads(path.read_text()).get(key, []):
            yield path, row


class TestMarketplaceExports(unittest.TestCase):
    def test_project_recipient_default_belongs_to_the_installing_site(self):
        rows = [
            (path, row)
            for path, row in exported_rows("custom_fields")
            if row.get("dt") == "Project" and row.get("fieldname") == "timesheet_email_list"
        ]
        self.assertEqual(len(rows), 1, "The Project recipient field must still be installed.")
        path, row = rows[0]
        # Omitting the key leaves new sites unconfigured and retains an existing
        # site's choice. An explicit null/empty value would overwrite that choice.
        self.assertNotIn("default", row, f"Recipient default is site-owned: {path}")

    def test_employee_and_asset_naming_choices_are_not_exported(self):
        overrides = [
            (str(path.relative_to(APP)), row.get("name"))
            for path, row in exported_rows("property_setters")
            if row.get("doc_type") in {"Employee", "Asset"}
            and row.get("field_name") == "naming_series"
            and row.get("property") in {"options", "default"}
        ]
        self.assertEqual(overrides, [], "Do not replace another site's naming-series choices.")


if __name__ == "__main__":
    unittest.main()
