"""Frozen internal approval batches and transactional email delivery without a bench."""

import copy
import importlib.util
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SIGNATURE = "data:image/png;base64,approved-signature"


class Record(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class Document(Record):
    def __init__(self, **values):
        super().__init__(values)
        object.__setattr__(self, "writes", [])
        object.__setattr__(self, "permission_checks", [])
        object.__setattr__(self, "deny_read", False)

    def as_dict(self):
        return copy.deepcopy(dict(self))

    def db_set(self, values):
        self.writes.append(copy.deepcopy(values))
        self.update(values)

    def check_permission(self, action):
        self.permission_checks.append(action)
        if self.deny_read and action == "read":
            raise PermissionError("Audit read permission required")


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestInternalTimesheetEmail(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("sys.path", [str(ROOT), *sys.path]))
        import verto.api

        self.callbacks = []
        self.queued = []
        self.savepoints = {}
        self.settings = Record(
            email_header_image="/files/logo.png", image_alt_text="Mine Site Support",
            email_recipients="office@example.test;accounts@example.test",
            bcc_email_list="audit@example.test", reply_to_email="reply@example.test",
            footer_html="<p>Configured footer</p>",
        )
        self.docs = [self.timesheet("TS-1", 0), self.timesheet("TS-2", 1)]
        self.audit = Document(
            doctype="Verto Internal Timesheet Approval", name="APPROVAL-1",
            approved_by="manager@example.test", signer_name="Office Manager",
            signature=SIGNATURE, approved_at=datetime(2026, 11, 30, 12, 30),
            timesheet_names=json.dumps([doc.name for doc in self.docs]),
            review_details="original audited review", email_status="Not Requested",
        )
        frappe = self.frappe = ModuleType("frappe")

        def whitelist(**options):
            def decorate(fn):
                fn.whitelist_options = options
                return fn
            return decorate

        frappe.whitelist = whitelist
        frappe._dict = Record
        frappe.session = SimpleNamespace(user="manager@example.test")
        frappe.set_user = Mock(side_effect=lambda user: setattr(frappe.session, "user", user))
        frappe.local = SimpleNamespace(site="verto.example.test")
        frappe.defaults = SimpleNamespace(get_global_default=lambda field: "Mine Site Support")
        frappe.get_single = Mock(side_effect=lambda name: self.settings)
        frappe.get_doc = Mock(side_effect=self.get_doc)
        frappe.get_print = Mock(side_effect=self.print_pdf)
        frappe.sendmail = Mock(side_effect=self.add_email)
        frappe.enqueue = Mock(return_value=None)
        frappe.get_all = Mock(return_value=[Record(name=self.audit.name)])
        frappe.log_error = Mock()
        frappe.get_traceback = Mock(return_value="Preparation traceback")
        frappe.db = SimpleNamespace(
            after_commit=SimpleNamespace(add=self.callbacks.append),
            savepoint=Mock(side_effect=self.savepoint), rollback=Mock(side_effect=self.rollback),
            commit=Mock(),
        )
        utils = ModuleType("frappe.utils")
        utils.cint = lambda value: int(value or 0)
        utils.flt = lambda value, precision=None: round(float(value or 0), precision) if precision is not None else float(value or 0)
        utils.nowdate = lambda: "2026-11-30"
        utils.getdate = lambda value=None: date.fromisoformat(str(value or "2026-11-30")[:10])
        utils.add_days = lambda value, days: utils.getdate(value) + timedelta(days=days)
        utils.formatdate = lambda value, pattern=None: str(value)
        utils.get_url = lambda path: "https://verto.example.test" + path
        frappe.utils = utils
        printview = ModuleType("frappe.www.printview")
        printview.cast_client_values = self.cast_client_values = Mock(side_effect=self.cast_print_values)
        self.enterContext(patch.dict(sys.modules, {
            "frappe": frappe, "frappe.utils": utils,
            "frappe.www": ModuleType("frappe.www"), "frappe.www.printview": printview,
        }))
        self.automate = load("internal_email_automate_test", "verto/api/automate.py")
        self.enterContext(patch.dict(sys.modules, {"verto.api.automate": self.automate}))
        self.enterContext(patch.object(verto.api, "automate", self.automate, create=True))
        approval = ModuleType("verto.api.internal_timesheet_approval")
        approval.require_approver = self.require_approver = Mock()
        self.enterContext(patch.dict(sys.modules, {"verto.api.internal_timesheet_approval": approval}))
        self.api = load("internal_email_test", "verto/api/internal_timesheet_email.py")

    @staticmethod
    def timesheet(name, docstatus):
        return Document(
            doctype="Timesheet", name=name, docstatus=docstatus, internal_approved=1,
            employee_approved="manager@example.test", employee_approval_name="Office Manager",
            approved_signature=SIGNATURE, custom_client_signed=1, custom_client_signature="ORIGINAL-CLIENT",
            custom_monday_date=date(2026, 11, 23), custom_sunday_date=date(2026, 11, 29),
            employee=f"EMP-{name}", employee_name="Alex Example", parent_project="PROJ-1",
            project_name="Shutdown & Day", total_hours=12,
            time_logs=[{"doctype": "Timesheet Detail", "name": f"ROW-{name}", "hours": 12,
                        "from_time": datetime(2026, 11, 23, 6), "to_time": datetime(2026, 11, 23, 18),
                        "description": "Original work", "project": "PROJ-1"}],
        )

    def get_doc(self, doctype, name=None, **kwargs):
        if isinstance(doctype, dict):
            return Document(**copy.deepcopy(doctype))
        self.assertEqual(doctype, self.api.AUDIT_DOCTYPE, "The worker must not reload current Timesheets")
        self.assertEqual(name, self.audit.name)
        self.assertTrue(kwargs.get("for_update"), "Audit lock protects concurrent worker/retry calls")
        return self.audit

    def print_pdf(self, doctype, name, **kwargs):
        self.assertEqual(self.frappe.session.user, "Administrator")
        self.assertEqual(doctype, "Timesheet")
        self.assertEqual(kwargs["print_format"], "Weekly Timesheet")
        self.assertTrue(kwargs["as_pdf"])
        doc = kwargs["doc"]
        self.assertEqual(doc.name, name)
        self.assertIsInstance(doc.custom_monday_date, date)
        self.assertIsInstance(doc.time_logs[0]["from_time"], datetime)
        return b"%PDF-1.7\n" + json.dumps(doc.as_dict(), sort_keys=True, default=str).encode()

    @staticmethod
    def cast_print_values(doc):
        doc.custom_monday_date = date.fromisoformat(doc.custom_monday_date)
        doc.custom_sunday_date = date.fromisoformat(doc.custom_sunday_date)
        for row in doc.time_logs:
            row["from_time"] = datetime.fromisoformat(row["from_time"])
            row["to_time"] = datetime.fromisoformat(row["to_time"])

    def rendered_snapshots(self):
        return [json.loads(json.dumps(call.kwargs["doc"].as_dict(), default=str))
                for call in self.frappe.get_print.call_args_list]

    def add_email(self, **values):
        queue = Record(name=f"MAIL-{len(self.queued) + 1}", **values)
        self.queued.append(queue)
        return queue

    def savepoint(self, name):
        self.savepoints[name] = (copy.deepcopy(dict(self.audit)), copy.deepcopy(self.queued))

    def rollback(self, save_point):
        audit, queued = self.savepoints[save_point]
        self.audit.clear()
        self.audit.update(audit)
        self.queued[:] = queued

    def freeze(self):
        return self.api.queue_approval_email(self.audit, self.docs)

    def prepare(self):
        self.api.prepare_approval_email(self.audit.name)

    def test_freezes_full_exact_batch_and_only_schedules_after_commit(self):
        result = self.freeze()
        self.assertEqual(result["status"], "Pending")
        snapshot = json.loads(self.audit.email_snapshot)
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual([doc["name"] for doc in snapshot["timesheets"]], ["TS-1", "TS-2"])
        self.assertEqual(snapshot["timesheets"][0]["time_logs"][0]["from_time"], "2026-11-23 06:00:00")
        self.assertEqual(snapshot["timesheets"][0]["approved_signature"], SIGNATURE)
        self.assertEqual(snapshot["timesheets"][1]["docstatus"], 1)
        self.assertEqual(self.audit.review_details, "original audited review")
        self.assertEqual(len(self.callbacks), 1)
        self.frappe.get_print.assert_not_called()
        self.frappe.sendmail.assert_not_called()
        self.frappe.enqueue.assert_not_called()
        self.frappe.db.commit.assert_not_called()
        self.callbacks[0]()
        args = self.frappe.enqueue.call_args.kwargs
        self.assertEqual(args["approval_name"], self.audit.name)
        self.assertEqual(args["queue"], "long")
        self.assertEqual(args["timeout"], 1800)
        self.assertTrue(args["deduplicate"])

    def test_one_email_has_all_frozen_pdfs_signatures_and_email_settings(self):
        self.freeze()
        original = json.loads(self.audit.email_snapshot)
        self.docs[0].time_logs[0]["hours"] = 99
        self.docs[0].approved_signature = "LATER-SIGNATURE"
        self.docs[1].docstatus = 2
        self.settings.email_recipients = "changed@example.test"
        self.settings.bcc_email_list = "changed-bcc@example.test"
        self.settings.reply_to_email = "changed-reply@example.test"
        self.prepare()
        self.frappe.sendmail.assert_called_once()
        mail = self.frappe.sendmail.call_args.kwargs
        self.assertEqual(mail["recipients"], ["office@example.test", "accounts@example.test"])
        self.assertEqual(mail["bcc"], ["audit@example.test"])
        self.assertEqual(mail["reply_to"], "reply@example.test")
        self.assertTrue(mail["delayed"])
        self.assertEqual(mail["reference_doctype"], self.api.AUDIT_DOCTYPE)
        self.assertEqual(mail["reference_name"], self.audit.name)
        self.assertIn("Office Manager", mail["message"])
        self.assertIn("Shutdown &amp; Day", mail["message"])
        self.assertIn("https://verto.example.test/files/logo.png", mail["message"])
        self.assertIn("Configured footer", mail["message"])
        self.assertEqual(len(mail["attachments"]), 2)
        rendered = self.rendered_snapshots()
        self.assertEqual(rendered, original["timesheets"])
        self.assertEqual(self.cast_client_values.call_count, 2)
        for attachment in mail["attachments"]:
            self.assertTrue(attachment["fname"].endswith(".pdf"))
            self.assertEqual(attachment["content_type"], "application/pdf")
            self.assertTrue(attachment["fcontent"].startswith(b"%PDF-"))
        self.assertEqual(self.audit.email_status, "Queued")
        self.assertEqual(self.audit.email_queue, "MAIL-1")
        self.assertEqual(self.frappe.session.user, "manager@example.test")
        self.frappe.db.commit.assert_not_called()

    def test_repeated_worker_and_retry_do_not_duplicate_existing_email(self):
        self.freeze()
        self.prepare()
        self.frappe.get_print.reset_mock()
        self.prepare()
        self.assertEqual(len(self.queued), 1)
        self.frappe.get_print.assert_not_called()
        self.frappe.sendmail.assert_called_once()
        self.audit.email_status = "Failed"  # An existing queue always wins over local status.
        callback_count = len(self.callbacks)
        result = self.api.retry_approval_email(self.audit.name)
        self.assertEqual(result["email_queue"], "MAIL-1")
        self.assertEqual(len(self.callbacks), callback_count)
        self.assertEqual(self.audit.email_queue, "MAIL-1")

    def test_one_bad_pdf_fails_the_whole_email_and_preserves_approval(self):
        self.freeze()
        self.frappe.get_print.side_effect = lambda doctype, name, **kw: b"%PDF-ok" if name == "TS-1" else b"<html>failed</html>"
        self.prepare()
        self.assertEqual(self.audit.email_status, "Failed")
        self.assertIn("TS-2", self.audit.email_error)
        self.assertFalse(self.audit.email_queue)
        self.frappe.sendmail.assert_not_called()
        self.assertEqual(self.queued, [])
        self.frappe.db.rollback.assert_called_once_with(save_point="internal_timesheet_email_prepare")
        self.assertTrue(all(doc.internal_approved and doc.approved_signature == SIGNATURE for doc in self.docs))
        self.assertEqual(self.audit.signature, SIGNATURE)
        self.assertEqual(self.frappe.session.user, "manager@example.test")

    def test_partial_queue_creation_is_rolled_back_before_recording_failure(self):
        self.freeze()

        def failing_send(**kwargs):
            self.add_email(**kwargs)
            raise RuntimeError("No outgoing email account")

        self.frappe.sendmail.side_effect = failing_send
        self.prepare()
        self.assertEqual(self.queued, [])
        self.assertFalse(self.audit.email_queue)
        self.assertEqual(self.audit.email_status, "Failed")
        self.assertEqual(self.audit.email_error, "No outgoing email account")
        self.frappe.log_error.assert_called_once()

    def test_missing_email_queue_result_is_failure_not_success(self):
        self.freeze()
        self.frappe.sendmail.side_effect = None
        self.frappe.sendmail.return_value = None
        self.prepare()
        self.assertEqual(self.audit.email_status, "Failed")
        self.assertFalse(self.audit.email_queue)
        self.assertIn("not added to Email Queue", self.audit.email_error)

    def test_unconfigured_recipients_keep_snapshots_for_an_authorised_retry(self):
        self.settings.email_recipients = ""
        result = self.freeze()
        self.assertEqual(result["status"], "Not Configured")
        self.assertEqual(self.callbacks, [])
        frozen_docs = json.loads(self.audit.email_snapshot)["timesheets"]
        self.docs[0].time_logs[0]["description"] = "Later edit"
        self.settings.email_recipients = "new-office@example.test"
        self.settings.bcc_email_list = "new-audit@example.test"
        result = self.api.retry_approval_email(self.audit.name)
        self.assertEqual(result["status"], "Pending")
        self.assertEqual(len(self.callbacks), 1)
        self.require_approver.assert_called_once()
        self.assertEqual(self.audit.permission_checks, ["read"])
        retried = json.loads(self.audit.email_snapshot)
        self.assertEqual(retried["timesheets"], frozen_docs)
        self.assertEqual(retried["email_settings"]["email_recipients"], ["new-office@example.test"])
        self.prepare()
        self.assertEqual(self.frappe.sendmail.call_args.kwargs["recipients"], ["new-office@example.test"])
        self.assertEqual(self.frappe.sendmail.call_args.kwargs["bcc"], ["new-audit@example.test"])

    def test_failed_pdf_retry_reuses_original_documents_and_queues_once(self):
        self.freeze()
        self.frappe.get_print.side_effect = RuntimeError("PDF renderer unavailable")
        self.prepare()
        frozen_docs = json.loads(self.audit.email_snapshot)["timesheets"]
        self.docs[0].time_logs[0]["hours"] = 30
        self.settings.reply_to_email = "updated-reply@example.test"
        self.assertEqual(self.api.retry_approval_email(self.audit.name)["status"], "Pending")
        self.frappe.get_print.side_effect = self.print_pdf
        self.frappe.get_print.reset_mock()
        self.prepare()
        self.assertEqual(len(self.queued), 1)
        self.assertEqual(self.rendered_snapshots(), frozen_docs)
        self.assertEqual(self.frappe.sendmail.call_args.kwargs["reply_to"], "updated-reply@example.test")

    def test_retry_rechecks_configuration_and_does_not_backfill_historical_approvals(self):
        self.settings.email_recipients = ""
        self.freeze()
        self.assertEqual(self.api.retry_approval_email(self.audit.name)["status"], "Not Configured")
        self.assertFalse(self.callbacks)
        self.audit.email_status = "Not Requested"
        self.audit.email_snapshot = None
        self.settings.email_recipients = "now-configured@example.test"
        self.assertEqual(self.api.retry_approval_email(self.audit.name)["status"], "Not Requested")
        self.assertFalse(self.callbacks)
        self.assertIsNone(self.audit.email_snapshot)

    def test_retry_requires_approver_and_audit_read_permissions(self):
        self.freeze()
        self.audit.email_status = "Failed"
        self.require_approver.side_effect = PermissionError("Approver required")
        self.frappe.get_doc.reset_mock()
        with self.assertRaises(PermissionError):
            self.api.retry_approval_email(self.audit.name)
        self.frappe.get_doc.assert_not_called()
        self.require_approver.side_effect = None
        object.__setattr__(self.audit, "deny_read", True)
        with self.assertRaises(PermissionError):
            self.api.retry_approval_email(self.audit.name)
        self.assertEqual(self.audit.email_status, "Failed")
        self.assertEqual(len(self.callbacks), 1)
        self.assertEqual(self.api.retry_approval_email.whitelist_options, {"methods": ["POST"]})
        self.assertFalse(hasattr(self.api.prepare_approval_email, "whitelist_options"))

    def test_redis_failure_keeps_pending_and_reconciliation_requeues(self):
        self.freeze()
        self.frappe.enqueue.side_effect = RuntimeError("Redis unavailable")
        self.assertFalse(self.callbacks[0]())
        self.assertEqual(self.audit.email_status, "Pending")
        self.frappe.log_error.assert_called_once()
        self.frappe.enqueue.side_effect = None
        self.api.reconcile_approval_emails()
        query = self.frappe.get_all.call_args.kwargs
        self.assertEqual(query["filters"], {"email_status": "Pending"})
        self.assertEqual(query["limit_page_length"], 25)
        self.assertEqual(self.frappe.enqueue.call_count, 2)
        self.assertEqual(self.frappe.enqueue.call_args.kwargs["approval_name"], self.audit.name)
        self.assertEqual(self.frappe.session.user, "manager@example.test")

    def test_more_than_100_recipients_cannot_escape_as_split_email_jobs(self):
        self.settings.email_recipients = ";".join(f"person{index}@example.test" for index in range(101))
        self.freeze()
        self.prepare()
        self.assertEqual(self.audit.email_status, "Failed")
        self.assertIn("100 or fewer", self.audit.email_error)
        self.frappe.get_print.assert_not_called()
        self.frappe.sendmail.assert_not_called()
        self.settings.email_recipients = ";".join(f"person{index}@example.test" for index in range(100))
        self.api.retry_approval_email(self.audit.name)
        self.prepare()
        self.assertEqual(self.audit.email_status, "Queued")
        self.assertEqual(len(self.frappe.sendmail.call_args.kwargs["recipients"]), 100)

    def test_worker_rejects_corrupt_or_mismatched_batch_before_rendering(self):
        self.freeze()
        valid = json.loads(self.audit.email_snapshot)
        mutations = [
            lambda s: s["timesheets"].pop(),
            lambda s: s["timesheets"].append(copy.deepcopy(s["timesheets"][0])),
            lambda s: s["timesheets"][0].update(doctype="Employee"),
            lambda s: s["timesheets"][0].update(internal_approved=0),
            lambda s: s["timesheets"][0].update(docstatus=2),
            lambda s: s["timesheets"][0].update(approved_signature="WRONG"),
            lambda s: s["timesheets"][0].update(employee_approved="another@example.test"),
            lambda s: s["timesheets"][0].update(employee_approval_name="Another person"),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                snapshot = copy.deepcopy(valid)
                mutate(snapshot)
                self.audit.email_snapshot = json.dumps(snapshot)
                self.audit.email_status = "Pending"
                self.prepare()
                self.assertEqual(self.audit.email_status, "Failed")
                self.frappe.get_print.assert_not_called()
                self.frappe.sendmail.assert_not_called()

    def test_queue_helper_refuses_unselected_or_unsigned_documents(self):
        with self.assertRaises(ValueError):
            self.api.queue_approval_email(self.audit, self.docs[:1])
        self.docs[0].internal_approved = 0
        with self.assertRaises(ValueError):
            self.freeze()
        self.assertEqual(self.audit.email_status, "Not Requested")
        self.assertFalse(self.callbacks)

    def test_long_unsafe_names_stay_safe_and_distinct_and_body_escapes_labels(self):
        for doc in self.docs:
            doc.employee_name = "../../name\\" + "long-name" * 50
            doc.project_name = "<img src=x onerror=alert(1)>"
        self.freeze()
        self.prepare()
        message = self.frappe.sendmail.call_args.kwargs
        names = [attachment["fname"] for attachment in message["attachments"]]
        self.assertEqual(len(set(names)), 2)
        for name in names:
            self.assertNotIn("/", name)
            self.assertNotIn("\\", name)
            self.assertLess(len(name), 200)
        self.assertNotIn("<img src=x", message["message"])
        self.assertIn("&lt;img src=x", message["message"])


if __name__ == "__main__":
    unittest.main()
