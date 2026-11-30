"""Keep shared-source deployment behind the Bench operator boundary."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.handler import execute_cmd
from frappe.tests import IntegrationTestCase

from verto.insights_safety_cross import actions, installer


class TestSafetyCrossOperatorBoundary(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.request = SimpleNamespace(method="POST")
        self.enterContext(patch.object(frappe.local, "request", self.request, create=True))
        self.enterContext(patch.object(frappe.local, "form_dict", frappe._dict(), create=True))
        self.enqueue = self.enterContext(patch.object(frappe, "enqueue"))
        self.process = self.enterContext(patch.object(actions.subprocess, "run"))

    def test_http_cannot_dispatch_deployment_even_as_administrator(self):
        commands = (
            "verto.insights_safety_cross.actions.queue_install_and_rebuild",
            "verto.insights_safety_cross.actions.install_and_rebuild",
            "verto.insights_safety_cross.installer.install",
            "verto.insights_safety_cross.installer.deploy",
            "verto.insights_safety_cross.installer.remove",
        )
        for method in ("GET", "POST"):
            self.request.method = method
            for command in commands:
                with self.subTest(method=method, command=command):
                    with self.assertRaises(frappe.PermissionError):
                        execute_cmd(command)
        self.enqueue.assert_not_called()
        self.process.assert_not_called()

    def test_read_only_status_remains_available_over_http(self):
        self.request.method = "GET"
        status = {"state": "installed", "bench_wide": True}
        with patch.object(actions, "_source_status", return_value=status):
            self.assertEqual(
                execute_cmd("verto.insights_safety_cross.actions.get_status"),
                status,
            )
        self.enqueue.assert_not_called()
        self.process.assert_not_called()

    def test_operator_console_can_still_queue_the_existing_worker(self):
        status = {"state": "available", "patch_version": installer.PATCH_VERSION}
        self.enqueue.return_value = SimpleNamespace(id="operator-safety-cross-job")
        with patch.object(actions, "_source_status", return_value=status), \
                patch.object(actions, "_set_deployment_state"):
            result = actions.queue_install_and_rebuild()
        self.assertTrue(result["queued"])
        self.assertFalse(result["already_running"])
        self.assertEqual(result["job_id"], "operator-safety-cross-job")
        self.enqueue.assert_called_once()
        self.assertEqual(
            self.enqueue.call_args.args,
            ("verto.insights_safety_cross.actions.install_and_rebuild",),
        )
        self.assertEqual(self.enqueue.call_args.kwargs["requested_by"], "Administrator")
        self.assertEqual(self.enqueue.call_args.kwargs["queue"], "long")
        self.process.assert_not_called()
