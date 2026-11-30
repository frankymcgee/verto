"""Isolated safety ownership and operator-guidance regressions."""

import importlib.util
from pathlib import Path
import subprocess
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).parents[1]


class TestSafetyRecordOwnership(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe._ = lambda value: value
        self.frappe.PermissionError = PermissionError
        self.frappe.db = SimpleNamespace(get_value=Mock())

        def throw(message, exception):
            raise exception(message)

        self.frappe.throw = throw
        self.enterContext(patch.dict("sys.modules", {"frappe": self.frappe}))
        spec = importlib.util.spec_from_file_location(
            "marketplace_safety_permissions", ROOT / "verto/safety/permissions.py",
        )
        self.permissions = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.permissions)

    def document(self, owner, previous_owner="author@example.test", *, is_new=False):
        return SimpleNamespace(
            doctype="Personal Fatigue Assessment", name="SAFETY-TEST",
            is_new=lambda: is_new,
            get=lambda field: owner if field == "owner" else None,
            get_doc_before_save=lambda: {"owner": previous_owner},
        )

    def test_unchanged_owner_is_accepted_without_rebinding_to_the_actor(self):
        self.frappe.session = SimpleNamespace(user="reviewer@example.test")
        self.permissions.validate_record_owner(self.document("author@example.test"))
        self.frappe.db.get_value.assert_not_called()

    def test_forged_owner_is_rejected_against_the_stored_snapshot(self):
        with self.assertRaises(PermissionError):
            self.permissions.validate_record_owner(self.document("other@example.test"))

    def test_missing_snapshot_is_checked_against_the_database(self):
        doc = self.document("other@example.test")
        doc.get_doc_before_save = lambda: None
        self.frappe.db.get_value.return_value = "author@example.test"
        with self.assertRaises(PermissionError):
            self.permissions.validate_record_owner(doc)
        self.frappe.db.get_value.assert_called_once_with(doc.doctype, doc.name, "owner")

    def test_unknown_stored_owner_does_not_authorise_a_save(self):
        doc = self.document("other@example.test")
        doc.get_doc_before_save = lambda: None
        self.frappe.db.get_value.return_value = None
        with self.assertRaises(PermissionError):
            self.permissions.validate_record_owner(doc)

    def test_new_record_ownership_remains_under_framework_control(self):
        self.permissions.validate_record_owner(self.document("operator@example.test", is_new=True))
        self.frappe.db.get_value.assert_not_called()


class TestSafetyCrossSettingsGuidance(unittest.TestCase):
    def test_deployment_button_displays_guidance_without_sending_an_rpc(self):
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const handlers = new Map();
const buttons = new Map();
const dialogs = [];
const calls = [];
const sandbox = {
  __: (text) => text,
  frappe: {
    ui: { form: { on: (doctype, handler) => handlers.set(doctype, handler) } },
    utils: { escape_html: (text) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;') },
    msgprint: (options) => dialogs.push(options),
    call: (options) => calls.push(options),
  },
};
const source = fs.readFileSync(process.argv[1], 'utf8');
vm.runInNewContext(source, sandbox);
handlers.get('Verto Mobile Settings').refresh({
  add_custom_button: (label, callback) => buttons.set(label, callback),
});
assert(buttons.has('Check Safety Cross Status'));
assert(buttons.has('Safety Cross Deployment Instructions'));
assert(!buttons.has('Install / Update & Rebuild'));
buttons.get('Safety Cross Deployment Instructions')();
assert.equal(calls.length, 0);
assert.equal(dialogs.length, 1);
assert(dialogs[0].message.includes('server operator or hosting provider'));
assert(dialogs[0].message.includes('verto.insights_safety_cross.installer.deploy'));
assert(!source.includes('verto.insights_safety_cross.actions.queue_install_and_rebuild'));
"""
        result = subprocess.run(
            ["node", "-e", script, str(ROOT / "verto/verto/doctype/verto_mobile_settings/verto_mobile_settings.js")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == "__main__":
    unittest.main()
