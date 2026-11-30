"""Verify SMS role/document boundaries against the installed v16 framework."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.core.doctype.sms_settings.sms_settings import check_sms_permission
from frappe.handler import execute_cmd
from frappe.tests import IntegrationTestCase

from verto.api import sms


class TestMarketplaceSMS(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_cache)
        self.delivery = self.enterContext(patch.object(sms, "send_sms"))
        self.user = "marketplace-sms-" + frappe.generate_hash(length=10) + "@example.test"
        with patch("frappe.core.doctype.user.user.throttle_user_creation"):
            frappe.get_doc({
                "doctype": "User", "email": self.user, "first_name": "SMS Test",
                "enabled": 1, "send_welcome_email": 0, "user_type": "System User",
                "roles": [{"role": "Sales User"}],
            }).insert(ignore_permissions=True)
        self.settings = frappe.get_single("SMS Settings")
        self.settings.update({
            "sms_gateway_url": "https://sms.example.test/send",
            "message_parameter": "message",
            "receiver_parameter": "to",
        })
        self.settings.set("allowed_roles", [])
        self.settings.save(ignore_permissions=True)
        self.values = {
            "message": "Please confirm, {{ first_name|upper }}.",
            "receiver_list": "Alex Morgan - +61 400 000 001",
        }

    def endpoints(self):
        return (sms.send_personalised_sms_preview, sms.send_personalised_sms_from_center)

    def test_real_sms_settings_gate_blocks_preview_and_send(self):
        frappe.set_user(self.user)
        for endpoint in self.endpoints():
            with self.subTest(endpoint=endpoint.__name__):
                with self.assertRaises(frappe.PermissionError):
                    endpoint("SMS Center", **self.values)
        self.delivery.assert_not_called()

    def test_sms_role_does_not_bypass_real_sms_center_permissions(self):
        self.settings.append("allowed_roles", {"role": "Sales User"})
        self.settings.save(ignore_permissions=True)
        frappe.set_user(self.user)
        check_sms_permission()
        self.assertFalse(frappe.has_permission("SMS Center", ptype="read"))
        for endpoint in self.endpoints():
            with self.subTest(endpoint=endpoint.__name__):
                with self.assertRaises(frappe.PermissionError):
                    endpoint("SMS Center", **self.values)
        self.delivery.assert_not_called()

    def test_authorised_preview_matches_delivery_without_calling_a_gateway(self):
        preview = sms.send_personalised_sms_preview("SMS Center", **self.values)
        self.delivery.assert_not_called()
        result = sms.send_personalised_sms_from_center("SMS Center", **self.values)
        self.assertEqual(result, {"sent": 1})
        self.assertIn("Please confirm, ALEX.", preview["message"])
        self.delivery.assert_called_once_with(["+61400000001"], preview["message"])

    def test_authorised_templates_cannot_call_frappe_database_helpers(self):
        for endpoint in self.endpoints():
            with self.subTest(endpoint=endpoint.__name__):
                with self.assertRaises(frappe.ValidationError):
                    endpoint(
                        "SMS Center",
                        receiver_list=self.values["receiver_list"],
                        message="{{ frappe.get_all('User', fields=['email']) }}",
                    )
        self.delivery.assert_not_called()

    def test_delivery_requires_post_but_preview_remains_read_only(self):
        values = frappe._dict(sms_center="SMS Center", **self.values)
        with patch.object(frappe.local, "request", SimpleNamespace(method="GET"), create=True), \
                patch.object(frappe.local, "form_dict", values, create=True):
            preview = execute_cmd("verto.api.sms.send_personalised_sms_preview")
            self.assertIn("Please confirm, ALEX.", preview["message"])
            with self.assertRaises(frappe.PermissionError):
                execute_cmd("verto.api.sms.send_personalised_sms_from_center")
            self.delivery.assert_not_called()
            frappe.local.request.method = "POST"
            self.assertEqual(
                execute_cmd("verto.api.sms.send_personalised_sms_from_center"),
                {"sent": 1},
            )
        self.delivery.assert_called_once_with(["+61400000001"], preview["message"])
