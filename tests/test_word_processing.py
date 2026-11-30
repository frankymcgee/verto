"""Exercise Word document processing without requiring a Frappe site."""

import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from docx import Document
from docx.oxml.ns import qn


class TestWordProcessing(unittest.TestCase):
    def setUp(self):
        frappe = ModuleType("frappe")
        frappe.log_error = Mock()
        self.enterContext(patch.dict("sys.modules", {"frappe": frappe}))
        spec = importlib.util.spec_from_file_location(
            "word_processing_under_test",
            Path(__file__).parents[1] / "verto/utils/word_processing.py",
        )
        self.processing = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.processing)

    def assert_toc_field(self, paragraph):
        fields = paragraph._element.findall(qn("w:fldSimple"))
        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0].get(qn("w:instr")), r"TOC \o 1-3 \h \z \u")
        self.assertEqual(paragraph.style.name, "TOC Heading")

    def test_updates_real_toc_paragraph_and_preserves_surrounding_content(self):
        document = Document()
        toc = document.add_paragraph("Contents", style="TOC Heading")
        body = document.add_paragraph("Project summary")
        body.add_run(" — reviewed").bold = True
        body_xml = body._element.xml

        self.processing.update_table_of_contents(document)

        self.assert_toc_field(toc)
        self.assertEqual(body._element.xml, body_xml)

    def test_document_without_toc_is_unchanged(self):
        document = Document()
        document.add_heading("Project summary", level=1)
        paragraph = document.add_paragraph("Contents in an ordinary paragraph")
        paragraph.add_run(" must remain intact").italic = True
        document.add_table(rows=1, cols=1).cell(0, 0).text = "Supporting record"
        original_xml = document._element.xml

        self.processing.update_table_of_contents(document)

        self.assertEqual(document._element.xml, original_xml)

    def test_processed_toc_and_merge_fields_survive_save_and_reopen(self):
        document = Document()
        document.add_paragraph("Contents", style="TOC Heading")
        document.add_heading("Project summary", level=1)
        document.add_paragraph("Project: «project»")

        with TemporaryDirectory() as directory:
            source = Path(directory) / "source.docx"
            output = Path(directory) / "processed.docx"
            document.save(source)

            self.processing.process_document(
                source, output, {"project": "Demonstration shutdown"},
            )
            reopened = Document(output)

        self.assert_toc_field(reopened.paragraphs[0])
        self.assertEqual(reopened.paragraphs[1].text, "Project summary")
        self.assertEqual(reopened.paragraphs[1].style.name, "Heading 1")
        self.assertEqual(reopened.paragraphs[2].text, "Project: Demonstration shutdown")


if __name__ == "__main__":
    unittest.main()
