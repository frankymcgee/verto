"""Thread notifications remain scoped to authorised channel subscribers."""

import importlib.util
from pathlib import Path
from types import ModuleType
import unittest
from unittest.mock import Mock, patch


class TestMarketplaceRavenRealtime(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe.whitelist = lambda **kwargs: lambda function: function
        self.frappe._ = lambda message: message
        self.frappe.publish_realtime = Mock()
        self.enterContext(patch.dict("sys.modules", {"frappe": self.frappe}))
        spec = importlib.util.spec_from_file_location(
            "marketplace_raven", Path(__file__).parents[1] / "verto/api/mobile/raven.py",
        )
        self.raven = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.raven)
        self.reply = {"name": "REPLY-1", "text": "Private thread reply", "channel_id": "THREAD-1"}
        self.enterContext(patch.object(
            self.raven, "_get_or_create_thread_for_message", return_value={"thread_id": "THREAD-1"},
        ))
        self.insert = self.enterContext(patch.object(self.raven, "_insert_text_message", return_value=self.reply))

    def test_reply_payload_is_published_only_to_its_channel_after_commit(self):
        result = self.raven.send_thread_reply("PARENT-1", "Private thread reply")

        self.insert.assert_called_once_with(channel_id="THREAD-1", text="Private thread reply", is_reply=0)
        self.frappe.publish_realtime.assert_called_once_with(
            event="verto_mobile_raven_thread_reply",
            message={
                "channel": "THREAD-1", "channel_id": "THREAD-1",
                "parent_message": "PARENT-1", "reply": self.reply,
            },
            doctype="Raven Channel",
            docname="THREAD-1",
            after_commit=True,
        )
        self.assertEqual(result, {"reply": self.reply, "thread_id": "THREAD-1"})

    def test_denied_reply_cannot_publish_a_thread_event(self):
        self.insert.side_effect = PermissionError("Channel is private")

        with self.assertRaises(PermissionError):
            self.raven.send_thread_reply("PARENT-1", "Not permitted")

        self.frappe.publish_realtime.assert_not_called()

    def test_realtime_failure_does_not_discard_a_saved_reply(self):
        self.frappe.publish_realtime.side_effect = RuntimeError("Realtime is temporarily unavailable")

        self.assertEqual(
            self.raven.send_thread_reply("PARENT-1", "Private thread reply"),
            {"reply": self.reply, "thread_id": "THREAD-1"},
        )


if __name__ == "__main__":
    unittest.main()
