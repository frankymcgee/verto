"""Exercise the public shutdown handover endpoint without contacting any provider."""

from datetime import datetime
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from test_handover_draft import field, Record


class TestShutdownFindings(unittest.TestCase):
    def setUp(self):
        import importlib

        frappe = ModuleType("frappe")
        frappe._ = str
        frappe.whitelist = lambda **_kwargs: lambda function: function
        frappe.PermissionError = PermissionError
        frappe.ValidationError = ValueError
        frappe.DoesNotExistError = FileNotFoundError
        frappe.session = SimpleNamespace(user="advisor@example.test")
        frappe.local = SimpleNamespace(response_headers={})
        frappe.db = SimpleNamespace(exists=Mock(return_value=True))
        frappe.log_error = Mock()
        frappe.has_permission = Mock(return_value=True)
        frappe.new_doc = Mock()

        def throw(message, exc=ValueError):
            raise exc(message)

        frappe.throw = throw
        utils = ModuleType("frappe.utils")
        utils.get_datetime = lambda value: datetime.fromisoformat(str(value))
        utils.get_system_timezone = lambda: "Australia/Perth"
        utils.strip_html_tags = str
        self.settings = {
            "shutdown_findings_enabled": 1, "shutdown_ccvs": 1,
            "shutdown_control_results": 1, "shutdown_watchlist": 1,
        }
        frappe.get_cached_doc = Mock(return_value=self.settings)
        self.project = Record(name="PROJECT-1")
        self.denied_records = set()
        frappe.get_doc = Mock(side_effect=lambda doctype, name: (
            self.project if doctype == "Project" else Record(denied=["read"] if name in self.denied_records else [])
        ))
        self.records = [
            Record(name="CCV-1", creation="2026-12-14 17:00:00", ccv_selected="Confined Space",
                   safety_category="Improvement Required", improvement_required="Barricading",
                   work_area="Area A", comments="private source note", cs_yes="Yes", cs_fixed="Yes (Fixed on the spot)",
                   cs_no="No", cs_na="N/A", cs_blank="", lo_old="No"),
            Record(name="CCV-2", creation="2026-12-14 18:00:00", ccv_selected="Confined Space",
                   safety_category="Improvement Required", improvement_required="Barricading",
                   work_area="Area A", cs_na=" N/A "),
        ]
        choices = "Yes\nYes (Fixed on the spot)\nNo\nN/A"
        specs = [
            field("link_project", "Link", options="Project"), field("ccv_selected", "Select"),
            field("safety_category", "Select"), field("improvement_required", "Select"),
            field("work_area"), field("comments"), field("private_field", permlevel=1),
            *[field(key, "Select", options=choices) for key in ("cs_yes", "cs_fixed", "cs_no", "cs_na", "cs_blank", "lo_old")],
        ]
        frappe.get_list = Mock(side_effect=lambda *args, **kwargs: self.records)
        frappe.get_meta = Mock(side_effect=lambda doctype: SimpleNamespace(fields={
            "Critical Control Verification": specs,
            "Safety Identification Rectification": [
                field("link_project", "Link", options="Project"), field("description_of_the_identification"),
            ],
            "Handover Information": [field(key, "Text Editor") for key in (
                "shift_findings", "ccv_snapshot", "upcoming_shift_focus")],
        }[doctype]))
        self.frappe = frappe
        paths = ("verto.api.mobile.handover_draft", "verto.api.mobile.shutdown_findings")
        # Keep fresh dependencies even when this runs with the rest of the bench suite.
        self.enterContext(patch.dict("sys.modules", {"frappe": frappe, "frappe.utils": utils}))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).parents[1]), *sys.path]))
        for path in paths:
            sys.modules.pop(path, None)
        handover = importlib.import_module(paths[0])
        package = importlib.import_module("verto.api.mobile")
        self.enterContext(patch.object(package, "handover_draft", handover))
        self.api = importlib.import_module(paths[1])
        self.real_generate = self.api._generate
        self.generate = self.enterContext(patch.object(self.api, "_generate", return_value="Noted [S1]"))

    def prepare(self, **options):
        return self.api.prepare_shutdown_findings(
            "Lead Safety Handover", "PROJECT-1", "2026-12-14 16:30:00", "2026-12-15 04:30:00", **options,
        )

    def test_readable_exact_project_period_and_applicable_answers(self):
        reply = self.prepare()
        kwargs = self.frappe.get_list.call_args.kwargs
        self.assertIn(["link_project", "=", "PROJECT-1"], kwargs["filters"])
        self.assertIn(["creation", ">=", "2026-12-14 16:30:00"], kwargs["filters"])
        self.assertIn(["creation", "<", "2026-12-15 04:30:00"], kwargs["filters"])
        self.assertIn(["docstatus", "!=", 2], kwargs["filters"])
        self.assertNotIn("private_field", kwargs["fields"])
        stats, = reply["observations"]
        self.assertEqual((stats["in_place"], stats["fixed"], stats["no"], stats["not_applicable"]), (1, 1, 1, 2))
        self.assertEqual(stats["in_place_percentage"], 33.3)
        self.assertIn("2 reports", reply["fields"]["upcoming_shift_focus"])
        self.assertIn("private source note", reply["sources"][0]["notes"])
        self.assertEqual(self.frappe.local.response_headers["Cache-Control"], "no-store")
        self.generate.assert_not_called()
        self.frappe.new_doc.assert_not_called()

    def test_off_and_unpermitted_project_never_query_safety_forms(self):
        self.settings["shutdown_findings_enabled"] = 0
        with self.assertRaises(PermissionError):
            self.prepare()
        self.settings["shutdown_findings_enabled"] = 1
        self.project["denied"] = ["read"]
        with self.assertRaises(PermissionError):
            self.prepare()
        self.frappe.get_list.assert_not_called()

    def test_astra_is_opt_in_and_outage_does_not_hide_recorded_results(self):
        with self.assertRaises(PermissionError):
            self.prepare(use_astra=True)
        self.settings["shutdown_astra_enabled"] = 1
        reply = self.prepare(use_astra=True)
        self.assertEqual(reply["model"], self.api.MODEL)
        self.assertEqual(reply["ai_draft"], "Noted [S1]")
        self.generate.side_effect = RuntimeError("provider example")
        reply = self.prepare(use_astra=True)
        self.assertFalse(reply["ai_draft"])
        self.assertTrue(reply["observations"])
        self.assertTrue(any("still available" in warning for warning in reply["warnings"]))

    def test_all_na_no_score_and_optional_sections_stay_off(self):
        self.records = [self.records[1]]
        self.assertIsNone(self.prepare()["observations"][0]["in_place_percentage"])
        self.settings["shutdown_control_results"] = 0
        self.settings["shutdown_watchlist"] = 0
        reply = self.prepare()
        self.assertEqual(reply["observations"], [])
        self.assertNotIn("ccv_snapshot", reply["fields"])
        self.assertNotIn("upcoming_shift_focus", reply["fields"])

    def test_provider_packet_restricts_data_and_rejects_nonexistent_source(self):
        sources, _metrics, _incomplete = self.api._collect(
            self.project, datetime(2026, 12, 14), datetime(2026, 12, 15),
            ["Critical Control Verification"], [],
        )
        create = Mock()
        photo = ModuleType("verto.api.mobile.ai_photo_analysis")
        photo._get_raven_ai_client = lambda: SimpleNamespace(
            with_options=lambda **_kwargs: SimpleNamespace(responses=SimpleNamespace(create=create)),
        )
        photo._serialise_ai_response = lambda response: response
        photo._validate_ai_response = Mock()
        parsing = ModuleType("verto.api.mobile.ai_photo_analysis_parsing")
        parsing.extract_output_text = Mock(return_value='{"bullets":[{"text":"Two findings noted","source_ids":["S1"]}]}')
        jha = ModuleType("verto.api.mobile.voice_jha")
        jha._get_peri_bot_doc = Mock()
        with patch.dict("sys.modules", {
            "verto.api.mobile.ai_photo_analysis": photo,
            "verto.api.mobile.ai_photo_analysis_parsing": parsing,
            "verto.api.mobile.voice_jha": jha,
        }):
            self.assertEqual(self.real_generate(sources), "• Two findings noted [S1]")
            kwargs = create.call_args.kwargs
            self.assertEqual(kwargs["model"], "gpt-6.3-astra")
            self.assertIs(kwargs["store"], False)
            for private in ("private source note", "CCV-1", "Area A", "/app/"):
                self.assertNotIn(private, kwargs["input"])
            parsing.extract_output_text.return_value = '{"bullets":[{"text":"Unsupported","source_ids":["S99"]}]}'
            with self.assertRaises(ValueError):
                self.real_generate(sources)

    def test_note_only_finding_surfaces_and_doc_denial_never_leaks(self):
        self.settings["shutdown_ccvs"] = 0
        self.settings["shutdown_rectifications"] = 1
        self.records = [
            Record(name="HAZ-1", creation="2026-12-14 17:00:00", description_of_the_identification="Damaged gate latch"),
            Record(name="HAZ-2", creation="2026-12-14 19:00:00", description_of_the_identification="Do not reveal"),
        ]
        self.denied_records.add("HAZ-2")
        reply = self.prepare()
        self.assertFalse(reply["can_apply"])
        self.assertEqual(reply["fields"], {})
        self.assertEqual(len(reply["sources"]), 1)
        self.records = [self.records[0]]
        readable = self.prepare()
        self.assertIn("Damaged gate latch [S1]", readable["fields"]["shift_findings"])
        self.assertNotIn("Do not reveal", str(reply))
        self.assertTrue(any("document level" in warning for warning in reply["warnings"]))

    def test_cap_can_hide_an_earlier_stop_work_so_refuses_to_apply_or_score(self):
        self.records = [
            Record(name=f"CCV-{number}", creation="2026-12-14 18:00:00", ccv_selected="Confined Space",
                   safety_category="Good Controls", cs_yes="Yes")
            for number in range(120)
        ] + [
            Record(name="CCV-earlier", creation="2026-12-14 17:00:00", ccv_selected="Confined Space",
                   safety_category="Stop Work - Reset Required", cs_no="No"),
        ]
        response = self.prepare(use_astra=False)
        self.assertEqual(len(response["sources"]), 120)
        self.assertFalse(response["can_apply"])
        self.assertEqual(response["observations"], [])
        self.assertEqual(response["fields"], {})
        self.assertTrue(any("Shorten the period" in warning for warning in response["warnings"]))
        self.generate.assert_not_called()

    def test_saved_narrative_keeps_received_time_scope_and_excludes_provider_warning(self):
        self.settings["shutdown_astra_enabled"] = 1
        self.generate.side_effect = RuntimeError("provider unusable")
        reply = self.prepare(use_astra=True)
        for name in ("shift_findings", "ccv_snapshot", "upcoming_shift_focus"):
            self.assertIn("2026-12-14 16:30:00 to before 2026-12-15 04:30:00 (Australia/Perth)", reply["fields"][name])
            self.assertIn("not a measure of shift-wide compliance", reply["fields"][name])
            self.assertNotIn("Astra could not", reply["fields"][name])
