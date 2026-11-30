"""Exercise document file boundaries without requiring a Frappe site."""

from io import BytesIO
import importlib.util
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import zlib
from zipfile import ZipFile

from docx import Document


ROOT = Path(__file__).parents[1]


def png(red, green, blue):
    """Build a valid one-pixel RGB PNG using only the standard library."""
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes((0, red, green, blue))))
        + chunk(b"IEND", b"")
    )


class TestMarketplaceDocumentFiles(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.site = self.directory / "site"
        for visibility in ("public", "private"):
            (self.site / visibility / "files").mkdir(parents=True)
        self.records = {}
        self.outputs = []
        self.output_payloads = []
        self.allowed_operations = {"create", "write"}
        self.frappe = ModuleType("frappe")
        self.frappe._ = lambda text: text
        self.frappe.PermissionError = PermissionError
        self.frappe.ValidationError = ValueError
        self.frappe.session = SimpleNamespace(user="author@example.test")
        self.frappe.log_error = Mock()
        self.whitelist_methods = None

        def whitelist(*, methods):
            self.whitelist_methods = methods
            return lambda function: function

        def throw(message, exception):
            raise exception(message)

        self.frappe.whitelist = whitelist
        self.frappe.throw = throw
        self.frappe.has_permission = Mock(
            side_effect=lambda doctype, operation: (
                doctype == "Generated Documents" and operation in self.allowed_operations
            ),
        )
        self.frappe.get_list = Mock(side_effect=self.list_files)
        self.frappe.get_doc = Mock(side_effect=self.get_doc)
        self.frappe.get_site_path = Mock(side_effect=lambda *parts: str(self.site.joinpath(*parts)))
        self.enterContext(patch.dict("sys.modules", {"frappe": self.frappe}))

        processing_spec = importlib.util.spec_from_file_location(
            "document_file_word_processing", ROOT / "verto/utils/word_processing.py",
        )
        processing = importlib.util.module_from_spec(processing_spec)
        processing_spec.loader.exec_module(processing)
        self.enterContext(patch.dict("sys.modules", {"verto.utils.word_processing": processing}))
        spec = importlib.util.spec_from_file_location(
            "marketplace_document_files", ROOT / "verto/api/process.py",
        )
        self.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.api)

        self.template_url = "/private/files/template.docx"
        self.template_path = self.site / "private/files/template.docx"
        document = Document()
        document.add_paragraph("Company: «company_name»")
        document.add_paragraph("Managing director: «managing_director»")
        document.add_picture(BytesIO(png(0, 0, 255)))
        document.save(self.template_path)
        self.template = self.register(self.template_url, self.template_path)

        self.logo_url = "/files/logo.png"
        self.logo_path = self.site / "public/files/logo.png"
        self.logo_path.write_bytes(png(255, 0, 0))
        self.logo = self.register(self.logo_url, self.logo_path)

    def register(self, file_url, path, *, readable=True, is_private=None):
        name = f"FILE-{len(self.records) + 1}"
        record = SimpleNamespace(
            name=name,
            file_url=file_url,
            is_private=(int(file_url.startswith("/private/files/")) if is_private is None else is_private),
            has_permission=Mock(return_value=readable),
            get_full_path=Mock(return_value=str(path)),
        )
        self.records[name] = record
        return record

    def list_files(self, doctype, *, filters, pluck, limit_page_length):
        self.assertEqual(doctype, "File")
        self.assertEqual(filters["is_folder"], 0)
        self.assertEqual(pluck, "name")
        self.assertEqual(limit_page_length, 0)
        return [name for name, record in self.records.items() if record.file_url == filters["file_url"]]

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, str):
            self.assertEqual(doctype, "File")
            return self.records[name]

        self.output_payloads.append(doctype.copy())
        file = SimpleNamespace(**doctype)

        def insert():
            self.assertEqual(file.doctype, "File")
            self.assertEqual(file.is_private, 1)
            file.owner = self.frappe.session.user
            file.file_url = f"/private/files/{file.file_name}"
            file.path = self.site / "private/files" / file.file_name
            file.path.write_bytes(file.content)
            self.outputs.append(file)
            return file

        file.insert = Mock(side_effect=insert)
        return file

    def generate(self, **overrides):
        arguments = {
            "input_file": self.template_url,
            "company_name": "Example Projects",
            "managing_director": "Alex Example",
            "company_logo": self.logo_url,
            "replacement_id": "image1",
            "abbreviation": "EP",
            "publish_date": "2026-01-01",
            "review_date": "2027-01-01",
        }
        arguments.update(overrides)
        return self.api.generate_document(**arguments)

    def assert_no_output(self):
        self.assertEqual(self.output_payloads, [])
        self.assertEqual(self.outputs, [])

    def test_valid_inputs_generate_a_private_owned_document_with_replaced_image(self):
        source = self.template_path.read_bytes()

        response = self.generate()

        self.assertEqual(response, {"url": self.outputs[0].file_url})
        output = self.outputs[0]
        self.assertEqual(output.owner, "author@example.test")
        self.assertRegex(output.file_name, r"^generated_[0-9a-f]{32}\.docx$")
        self.assertEqual(
            set(self.output_payloads[0]), {"doctype", "file_name", "content", "is_private"},
        )
        reopened = Document(BytesIO(output.content))
        self.assertEqual(reopened.paragraphs[0].text, "Company: Example Projects")
        self.assertEqual(reopened.paragraphs[1].text, "Managing director: Alex Example")
        with ZipFile(BytesIO(output.content)) as archive:
            self.assertEqual(archive.read("word/media/image1.png"), self.logo_path.read_bytes())
        self.assertEqual(self.template_path.read_bytes(), source)
        self.template.has_permission.assert_called_once_with("read")
        self.logo.has_permission.assert_called_once_with("read")
        self.assertEqual(self.whitelist_methods, ["POST"])

    def test_public_template_and_private_logo_are_supported(self):
        public_template = self.site / "public/files/public-template.docx"
        public_template.write_bytes(self.template_path.read_bytes())
        self.register("/files/public-template.docx", public_template)
        private_logo = self.site / "private/files/private-logo.png"
        private_logo.write_bytes(self.logo_path.read_bytes())
        self.register("/private/files/private-logo.png", private_logo)

        self.generate(input_file="/files/public-template.docx", company_logo="/private/files/private-logo.png")

        self.assertEqual(len(self.outputs), 1)

    def test_role_permission_is_checked_before_file_queries_or_io(self):
        self.allowed_operations.clear()
        with self.assertRaises(PermissionError):
            self.generate()
        self.frappe.get_list.assert_not_called()
        self.frappe.get_site_path.assert_not_called()
        self.assert_no_output()

    def test_guest_is_denied_even_if_a_custom_role_check_were_to_allow_creation(self):
        self.frappe.session.user = "Guest"
        with self.assertRaises(PermissionError):
            self.generate()
        self.frappe.get_list.assert_not_called()
        self.frappe.has_permission.assert_not_called()
        self.assert_no_output()

    def test_existing_record_write_permission_is_sufficient(self):
        self.allowed_operations = {"write"}
        self.generate()
        self.assertEqual(len(self.outputs), 1)
        self.frappe.has_permission.assert_any_call("Generated Documents", "write")

    def test_create_permission_is_sufficient(self):
        self.allowed_operations = {"create"}
        self.generate()
        self.assertEqual(len(self.outputs), 1)

    def test_unsafe_urls_are_rejected_before_file_queries(self):
        unsafe_urls = (
            "../../site_config.json", "/files/../../site_config.json",
            "/private/files/../private-data.docx", "/files/%2e%2e/private-data.docx",
            "/files/./template.docx", "/files/..\\site_config.json",
            "/files/template.docx\x00", "/files/template.docx?download=1",
            "/files/template.docx#fragment", "/etc/passwd",
            "https://example.test/template.docx", "//example.test/files/template.docx",
            None, ["/files/template.docx"],
        )
        for file_url in unsafe_urls:
            with self.subTest(file_url=file_url), self.assertRaises(PermissionError):
                self.generate(input_file=file_url)
        self.frappe.get_list.assert_not_called()
        self.frappe.get_site_path.assert_not_called()
        self.assert_no_output()

    def test_unregistered_local_file_is_not_read(self):
        unregistered = self.site / "private/files/unregistered.docx"
        unregistered.write_bytes(self.template_path.read_bytes())
        with self.assertRaises(PermissionError):
            self.generate(input_file="/private/files/unregistered.docx")
        self.frappe.get_site_path.assert_not_called()
        self.assert_no_output()

    def test_unreadable_template_is_denied_before_its_path_is_resolved(self):
        self.template.has_permission.return_value = False
        with self.assertRaises(PermissionError):
            self.generate()
        self.template.get_full_path.assert_not_called()
        self.logo.get_full_path.assert_not_called()
        self.assert_no_output()

    def test_unreadable_logo_is_denied_before_its_path_is_resolved(self):
        self.logo.has_permission.return_value = False
        with self.assertRaises(PermissionError):
            self.generate()
        self.logo.get_full_path.assert_not_called()
        self.assert_no_output()

    def test_readable_copy_is_allowed_when_another_file_row_is_unreadable(self):
        self.template.has_permission.return_value = False
        readable = self.register(self.template_url, self.template_path)
        self.generate()
        self.template.get_full_path.assert_not_called()
        readable.has_permission.assert_called_once_with("read")
        self.assertEqual(len(self.outputs), 1)

    def test_canonical_path_cannot_escape_through_file_metadata_or_a_symlink(self):
        outside = self.directory / "outside.docx"
        outside.write_bytes(self.template_path.read_bytes())
        symlink = self.site / "private/files/linked.docx"
        symlink.symlink_to(outside)
        cases = (
            ("/private/files/outside.docx", outside),
            ("/private/files/linked.docx", symlink),
            ("/private/files/wrong-root.docx", self.site / "public/files/wrong-root.docx"),
        )
        cases[-1][1].write_bytes(self.template_path.read_bytes())
        for url, path in cases:
            with self.subTest(url=url):
                self.register(url, path)
                with self.assertRaises(PermissionError):
                    self.generate(input_file=url)
        self.assert_no_output()

    def test_missing_paths_and_directories_are_not_templates(self):
        for url, path in (
            ("/private/files/missing.docx", self.site / "private/files/missing.docx"),
            ("/private/files/directory.docx", self.site / "private/files"),
        ):
            with self.subTest(url=url):
                self.register(url, path)
                with self.assertRaises(PermissionError):
                    self.generate(input_file=url)
        self.assert_no_output()

    def test_file_privacy_must_match_its_local_url(self):
        self.template.is_private = 0
        with self.assertRaises(PermissionError):
            self.generate()
        self.template.get_full_path.assert_not_called()
        self.assert_no_output()

    def test_non_image_bytes_cannot_be_embedded_as_a_logo(self):
        self.logo_path.write_bytes(b"This is private text, not an image.")
        with self.assertRaisesRegex(ValueError, "supported image"):
            self.generate()
        self.assert_no_output()

    def test_non_docx_template_is_rejected(self):
        text = self.site / "private/files/text.txt"
        text.write_text("Sample text", encoding="utf-8")
        self.register("/private/files/text.txt", text)
        with self.assertRaisesRegex(ValueError, "DOCX"):
            self.generate(input_file="/private/files/text.txt")
        self.assert_no_output()

    def test_empty_replacement_identifier_cannot_replace_an_arbitrary_image(self):
        with self.assertRaisesRegex(ValueError, "replacement identifier"):
            self.generate(replacement_id=" ")
        self.assert_no_output()

    def test_legacy_relative_and_encoded_attach_urls_resolve_through_file_records(self):
        self.generate(input_file="private/files/template.docx", company_logo="files/lo%67o.png")
        self.assertEqual(len(self.outputs), 1)

    def test_repeated_generation_by_different_actors_preserves_earlier_output(self):
        first = self.generate()
        first_output = self.outputs[0]
        first_content = first_output.path.read_bytes()
        self.frappe.session.user = "second-author@example.test"

        second = self.generate(company_name="Another Example Company")

        self.assertNotEqual(first["url"], second["url"])
        self.assertEqual(first_output.path.read_bytes(), first_content)
        self.assertEqual(self.outputs[0].owner, "author@example.test")
        self.assertEqual(self.outputs[1].owner, "second-author@example.test")
        self.assertEqual(Document(self.outputs[1].path).paragraphs[0].text, "Company: Another Example Company")


if __name__ == "__main__":
    unittest.main()
