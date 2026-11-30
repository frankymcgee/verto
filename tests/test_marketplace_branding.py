"""Tenant branding and Raven routing, with all delivery and database calls isolated."""

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from urllib.parse import quote
import unittest
from unittest.mock import Mock, patch

from jinja2 import Environment, StrictUndefined


class AttributeDict(dict):
    __getattr__ = dict.get

    def __setattr__(self, name, value):
        self[name] = value


class TestMarketplaceBranding(unittest.TestCase):
    def setUp(self):
        self.frappe = ModuleType("frappe")
        self.frappe.__path__ = []
        self.frappe.whitelist = lambda **kwargs: lambda function: function
        self.frappe._dict = AttributeDict
        self.frappe.session = SimpleNamespace(user="worker@example.test")
        self.frappe.local = SimpleNamespace(site="client.example.test")
        self.frappe.defaults = SimpleNamespace(get_global_default=Mock(return_value=None))
        self.frappe.db = SimpleNamespace(
            get_single_value=Mock(return_value=None),
            get_value=Mock(return_value=None),
        )
        self.frappe.get_doc = Mock()
        self.frappe.get_single = Mock(return_value={})
        self.frappe.get_cached_doc = Mock(return_value={})
        environment = Environment(autoescape=False, undefined=StrictUndefined)
        self.frappe.render_template = lambda template, context: environment.from_string(template).render(context)
        utils = ModuleType("frappe.utils")
        for name in ("add_days", "cint", "flt", "nowdate", "getdate"):
            setattr(utils, name, Mock())
        utils.quote = quote
        utils.get_url = lambda value: "https://client.example.test" + value if value.startswith("/") else value
        self.frappe.utils = utils
        exceptions = ModuleType("frappe.exceptions")
        exceptions.ValidationError = ValueError
        sms_settings = ModuleType("frappe.core.doctype.sms_settings.sms_settings")
        sms_settings.check_sms_permission = Mock()
        self.send_sms = sms_settings.send_sms = Mock()
        self.enterContext(patch.dict("sys.modules", {
            "frappe": self.frappe,
            "frappe.utils": utils,
            "frappe.exceptions": exceptions,
            "frappe.core.doctype.sms_settings.sms_settings": sms_settings,
        }))

    def load(self, relative_path):
        spec = importlib.util.spec_from_file_location(
            "marketplace_" + relative_path.replace("/", "_").replace(".", "_"),
            Path(__file__).parents[1] / relative_path,
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def sms_document(self):
        self.frappe.get_doc.return_value = SimpleNamespace(
            message="Shift begins at 07:00.",
            receiver_list="Taylor Example - +61 400 000 001\nAlex Example - +61 400 000 002",
            check_permission=Mock(),
        )

    def test_sms_preview_and_delivery_use_the_same_configured_company_or_fallback(self):
        sms = self.load("verto/api/sms.py")
        self.sms_document()
        for company, expected in (("Client Engineering", "Client Engineering"), (None, "Verto"), ("", "Verto")):
            with self.subTest(company=company):
                self.send_sms.reset_mock()
                self.frappe.defaults.get_global_default.return_value = company
                preview = sms.send_personalised_sms_preview("SMS-TEST")
                self.send_sms.assert_not_called()
                result = sms.send_personalised_sms_from_center("SMS-TEST")

                self.assertEqual(result, {"sent": 2})
                self.assertEqual(preview["message"], f"Hi Taylor,\nShift begins at 07:00.\n\n{expected}")
                self.assertEqual(self.send_sms.call_args_list[0].args, (["+61400000001"], preview["message"]))
                self.assertEqual(
                    self.send_sms.call_args_list[1].args,
                    (["+61400000002"], f"Hi Alex,\nShift begins at 07:00.\n\n{expected}"),
                )

    def test_sms_live_form_values_and_company_template_characters_are_preserved(self):
        sms = self.load("verto/api/sms.py")
        self.sms_document()
        self.frappe.defaults.get_global_default.return_value = "Client {{ organisation }} & Co"
        values = {
            "message": "Please confirm, {{ first_name }}.",
            "receiver_list": "Morgan Example - +61 400 000 003",
        }

        preview = sms.send_personalised_sms_preview("SMS-TEST", **values)
        sms.send_personalised_sms_from_center("SMS-TEST", **values)

        self.assertEqual(preview["message"], "Hi Morgan,\nPlease confirm, Morgan.\n\nClient {{ organisation }} & Co")
        self.send_sms.assert_called_once_with(["+61400000003"], preview["message"])

    def test_sms_empty_receiver_list_does_not_send_or_resolve_branding(self):
        sms = self.load("verto/api/sms.py")
        self.sms_document()

        self.assertIsNone(sms.send_personalised_sms_preview("SMS-TEST", receiver_list=""))
        self.assertEqual(sms.send_personalised_sms_from_center("SMS-TEST", receiver_list=""), {"sent": 0})
        self.send_sms.assert_not_called()
        self.frappe.defaults.get_global_default.assert_not_called()

    def load_raven_trigger(self):
        hooks = self.load("verto/api/hooks.py")
        prompts = self.load("verto/api/peri/prompts.py")
        self.enterContext(patch.dict("sys.modules", {
            "verto.api.hooks": hooks,
            "verto.api.peri.prompts": prompts,
        }))
        return hooks, self.load("verto/api/peri/raven_dashboard_trigger.py")

    def test_raven_workspace_setting_is_retained_by_dashboard_command_and_url(self):
        hooks, trigger = self.load_raven_trigger()
        self.frappe.db.get_single_value.return_value = "  Client Operations  "
        create_channel = self.enterContext(patch.object(trigger, "get_or_create_peri_channel", return_value="client-peri"))
        send_message = self.enterContext(patch.object(trigger, "send_raven_message", return_value="message-test"))

        result = trigger.send_dashboard_analysis_command("Demo project")

        self.assertEqual(hooks.get_default_raven_workspace(), "Client Operations")
        self.assertEqual(create_channel.call_args.kwargs["workspace"], "Client Operations")
        self.assertEqual(result["raven_url"], "/raven/Client%20Operations/client-peri")
        self.assertEqual(send_message.call_args.kwargs["channel_id"], "client-peri")
        self.assertEqual(result["message_name"], "message-test")

    def test_raven_default_is_neutral_when_workspace_is_not_configured(self):
        hooks, _trigger = self.load_raven_trigger()
        self.assertEqual(hooks.get_default_raven_workspace(), "Raven")

    def test_raven_reuses_the_channel_in_the_configured_workspace(self):
        _hooks, trigger = self.load_raven_trigger()
        channels = [
            {"name": "other-channel", "channel_name": "Worker _ P.E.R.I.", "workspace": "Other workspace"},
            {"name": "client-channel", "channel_name": "Worker _ P.E.R.I.", "workspace": "Client Operations"},
        ]

        def get_value(doctype, filters, field):
            return next((row[field] for row in channels if all(row.get(key) == value for key, value in filters.items())), None)

        self.frappe.db.get_value.side_effect = get_value
        channel = trigger.get_or_create_peri_channel("Worker _ P.E.R.I.", "Client Operations", "worker@example.test")

        self.assertEqual(channel, "client-channel")
        self.frappe.get_doc.assert_not_called()

    def test_raven_creates_a_channel_when_only_another_workspace_has_the_name(self):
        _hooks, trigger = self.load_raven_trigger()
        other_channel = {"name": "other-channel", "channel_name": "Worker _ P.E.R.I.", "workspace": "Other workspace"}

        def get_value(doctype, filters, field):
            return other_channel[field] if all(other_channel.get(key) == value for key, value in filters.items()) else None

        self.frappe.db.get_value.side_effect = get_value
        new_channel = SimpleNamespace(name="client-channel", insert=Mock())
        self.frappe.get_doc.return_value = new_channel
        add_member = self.enterContext(patch.object(trigger, "add_channel_member"))

        channel = trigger.get_or_create_peri_channel("Worker _ P.E.R.I.", "Client Operations", "worker@example.test")

        self.assertEqual(channel, "client-channel")
        self.assertEqual(self.frappe.get_doc.call_args.args[0]["workspace"], "Client Operations")
        new_channel.insert.assert_called_once()
        add_member.assert_called_once_with("client-channel", "worker@example.test")

    def test_jha_print_preserves_configured_company_header_and_uploaded_logo(self):
        printing = self.load("verto/api/mobile/voice_jha_print.py")
        self.frappe.get_cached_doc.return_value = {
            "jha_print_company_name": "Client Engineering",
            "jha_print_header_text": "CLIENT FIELD SERVICES",
            "jha_print_logo": "/private/files/client-logo.png",
            "jha_print_font": "Georgia",
        }
        print_logo = self.enterContext(patch.object(printing, "_print_logo", return_value="data:image/png;base64,logo"))

        branding = printing.jha_print_branding()

        self.assertEqual(branding["company_name"], "Client Engineering")
        self.assertEqual(branding["header_text"], "CLIENT FIELD SERVICES")
        self.assertEqual(branding["font_family"], "Georgia, 'Times New Roman', serif")
        self.assertEqual(branding["logo"], "data:image/png;base64,logo")
        print_logo.assert_called_once_with("/private/files/client-logo.png")

    def test_jha_print_without_company_uses_neutral_fallback(self):
        printing = self.load("verto/api/mobile/voice_jha_print.py")
        branding = printing.jha_print_branding()

        self.assertEqual(branding["company_name"], "Verto")
        self.assertEqual(branding["header_text"], "VERTO")
        self.assertEqual(branding["logo"], "")

    def test_configured_email_footer_and_header_image_remain_effective(self):
        automate = self.load("verto/api/automate.py")
        self.frappe.get_single.return_value = {
            "footer_html": "<p>Kind regards, Client Engineering</p>",
            "email_header_image": "/files/client-logo.png",
            "image_alt_text": "Client Engineering",
        }

        settings = automate.get_verto_mobile_email_settings()

        self.assertEqual(settings.footer_html, "<p>Kind regards, Client Engineering</p>")
        self.assertEqual(settings.email_header_image, "https://client.example.test/files/client-logo.png")
        self.assertEqual(settings.image_alt_text, "Client Engineering")


if __name__ == "__main__":
    unittest.main()
