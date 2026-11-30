"""Exercise SMS permissions and real Jinja isolation without sending messages."""

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


class TestMarketplaceSMSSecurity(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe.__path__ = []
        self.frappe.whitelist = lambda **kwargs: lambda function: function
        self.frappe.ValidationError = ValueError
        self.frappe.throw = lambda message, exception: self._raise(exception(message))
        self.frappe.defaults = SimpleNamespace(
            get_global_default=Mock(return_value="Example Operations"),
        )
        self.doc = SimpleNamespace(
            message="Please confirm, {{ first_name }}.",
            receiver_list="Alex Morgan - +61 400 000 001",
            check_permission=Mock(),
        )
        self.frappe.get_doc = Mock(return_value=self.doc)
        self.frappe.render_template = Mock(side_effect=AssertionError("Frappe template globals exposed"))
        self.frappe.db = SimpleNamespace(get_value=Mock(), get_all=Mock())
        sms_settings = ModuleType("frappe.core.doctype.sms_settings.sms_settings")
        self.check_sms_permission = sms_settings.check_sms_permission = Mock()
        self.send_sms = sms_settings.send_sms = Mock()
        self.enterContext(patch.dict("sys.modules", {
            "frappe": self.frappe,
            "frappe.core.doctype.sms_settings.sms_settings": sms_settings,
        }))
        spec = importlib.util.spec_from_file_location(
            "marketplace_security_sms",
            Path(__file__).parents[1] / "verto/api/sms.py",
        )
        self.sms = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.sms)

    @staticmethod
    def _raise(exception):
        raise exception

    def endpoints(self):
        return (
            (self.sms.send_personalised_sms_preview, "read"),
            (self.sms.send_personalised_sms_from_center, "write"),
        )

    def test_sms_role_denial_precedes_saved_recipient_reads_and_rendering(self):
        self.check_sms_permission.side_effect = PermissionError("SMS is not allowed")
        for endpoint, _permission in self.endpoints():
            with self.subTest(endpoint=endpoint.__name__):
                with self.assertRaises(PermissionError):
                    endpoint("SMS Center", message="{{ frappe.db.get_value('User', 'Administrator', 'email') }}")
        self.frappe.get_doc.assert_not_called()
        self.frappe.defaults.get_global_default.assert_not_called()
        self.frappe.render_template.assert_not_called()
        self.send_sms.assert_not_called()

    def test_document_denial_precedes_rendering_even_with_sms_role(self):
        self.doc.check_permission.side_effect = PermissionError("SMS Center is not readable")
        for endpoint, permission in self.endpoints():
            with self.subTest(endpoint=endpoint.__name__):
                self.doc.check_permission.reset_mock()
                with self.assertRaises(PermissionError):
                    endpoint("SMS Center")
                self.doc.check_permission.assert_called_once_with(permission)
        self.frappe.defaults.get_global_default.assert_not_called()
        self.send_sms.assert_not_called()

    def test_authorised_preview_and_send_keep_filters_and_personalisation(self):
        text = "{{ full_name|upper }}: {{ mobile_no }} {% if first_name %}ready{% endif %}"
        preview = self.sms.send_personalised_sms_preview("SMS Center", message=text)
        self.doc.check_permission.assert_called_once_with("read")
        self.send_sms.assert_not_called()
        self.doc.check_permission.reset_mock()

        self.assertEqual(
            self.sms.send_personalised_sms_from_center("SMS Center", message=text),
            {"sent": 1},
        )
        self.doc.check_permission.assert_called_once_with("write")
        self.assertEqual(self.check_sms_permission.call_count, 2)
        self.assertEqual(
            preview["message"],
            "Hi Alex,\nALEX MORGAN: +61400000001 ready\n\nExample Operations",
        )
        self.send_sms.assert_called_once_with(["+61400000001"], preview["message"])
        self.frappe.render_template.assert_not_called()

    def test_templates_cannot_reach_database_globals_or_python_internals(self):
        templates = (
            "{{ frappe.db.get_value('User', 'Administrator', 'email') }}",
            "{{ frappe.get_all('User') }}",
            "{{ get_doc('User', 'Administrator') }}",
            "{{ company.__class__.__mro__ }}",
            "{{ cycler.__init__.__globals__ }}",
            "{% include '/etc/passwd' %}",
        )
        for template in templates:
            for endpoint, _permission in self.endpoints():
                with self.subTest(template=template, endpoint=endpoint.__name__):
                    with self.assertRaisesRegex(ValueError, "Invalid SMS template"):
                        endpoint("SMS Center", message=template)
        self.frappe.db.get_value.assert_not_called()
        self.frappe.db.get_all.assert_not_called()
        self.frappe.render_template.assert_not_called()
        self.send_sms.assert_not_called()

    def test_invalid_template_never_sends(self):
        with self.assertRaisesRegex(ValueError, "Invalid SMS template"):
            self.sms.send_personalised_sms_from_center("SMS Center", message="{{ first_name")
        self.send_sms.assert_not_called()

    def test_context_values_are_not_evaluated_as_templates(self):
        self.frappe.defaults.get_global_default.return_value = "Example {{ frappe.db.get_all('User') }}"
        preview = self.sms.send_personalised_sms_preview("SMS Center")
        self.assertTrue(preview["message"].endswith("Example {{ frappe.db.get_all('User') }}"))
        self.frappe.db.get_all.assert_not_called()


if __name__ == "__main__":
    unittest.main()
