"""Generate actual DOCX files through real Frappe permissions and File storage."""

import hashlib
from io import BytesIO
from pathlib import Path
import struct
from unittest.mock import patch
import zlib

import frappe
from frappe import client
from frappe.permissions import add_permission, update_permission_property
from frappe.tests import IntegrationTestCase
from docx import Document

from verto.api import process


class TestMarketplaceDocumentFiles(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        previous_user = frappe.session.user
        frappe.set_user("Administrator")
        self.addCleanup(frappe.set_user, previous_user)
        self.addCleanup(frappe.clear_cache)
        self.suffix = frappe.generate_hash(length=10)
        # A real System Manager can generate documents but is not Administrator:
        # core File permissions still deny another user's unattached private file.
        self.actor = self._user("generator", "System Manager")
        self.other = self._user("other", "Desk User")
        frappe.set_user(self.actor)

    def _user(self, label, role):
        name = f"document-files-{label}-{self.suffix}@example.test"
        with patch("frappe.core.doctype.user.user.throttle_user_creation"):
            frappe.get_doc({
                "doctype": "User", "email": name, "first_name": "Synthetic Document User",
                "enabled": 1, "send_welcome_email": 0, "user_type": "System User",
                "roles": [{"role": role}],
            }).insert(ignore_permissions=True)
        return name

    def _png(self, label):
        """Build a valid one-pixel RGB fixture without an image dependency."""
        def chunk(kind, data):
            return (
                struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
            )

        colour = hashlib.sha256(f"{self.suffix}-{label}".encode()).digest()[:3]
        return (
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00" + colour))
            + chunk(b"IEND", b"")
        )

    def _docx(self, label, *, image=False):
        document = Document()
        document.add_paragraph(f"Synthetic template {self.suffix} {label}")
        for field in ("company_name", "managing_director", "abbreviation", "publish_date", "review_date"):
            document.add_paragraph(f"«{field}»")
        if image:
            document.add_picture(BytesIO(self._png("original-logo")))
        buffer = BytesIO()
        document.save(buffer)
        return buffer.getvalue()

    def _file(self, label, content, *, owner=None, private=True, extension="docx"):
        previous_user = frappe.session.user
        frappe.set_user(owner or self.actor)
        try:
            return frappe.get_doc({
                "doctype": "File", "file_name": f"{label}-{self.suffix}.{extension}",
                "content": content, "is_private": int(private),
            }).insert()
        finally:
            frappe.set_user(previous_user)

    def _generate(self, input_file, **changes):
        values = {
            "input_file": input_file,
            "company_name": "Example Operations",
            "managing_director": "Alex Morgan",
            "company_logo": "",
            "replacement_id": "image1",
            "abbreviation": "EXO",
            "publish_date": "2026-11-30",
            "review_date": "2027-11-30",
        }
        values.update(changes)
        return process.generate_document(**values)

    def _output(self, response, *, owner=None):
        self.assertEqual(set(response), {"url"})
        self.assertTrue(response["url"].startswith("/private/files/"))
        name = frappe.db.get_value("File", {
            "file_url": response["url"], "owner": owner or self.actor,
        }, "name")
        self.assertTrue(name, "The returned URL must have an actor-owned File record.")
        output = frappe.get_doc("File", name)
        self.assertEqual(output.is_private, 1)
        self.assertEqual(output.owner, owner or self.actor)
        self.assertFalse(output.attached_to_doctype)
        self.assertFalse(output.attached_to_name)
        self.assertFalse(output.attached_to_field)
        path = Path(output.get_full_path()).resolve()
        self.assertTrue(path.is_file())
        self.assertTrue(path.is_relative_to(Path(frappe.get_site_path("private", "files")).resolve()))
        return output

    def _blob(self, *parts, content):
        path = Path(frappe.get_site_path(*parts)).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_public_and_private_attach_urls_generate_real_docx_and_replace_embedded_logo(self):
        self.assertTrue(frappe.has_permission("Generated Documents", "create"))
        for private in (False, True):
            with self.subTest(private=private):
                original = self._docx(f"input-{private}", image=True)
                source = self._file(f"input-{private}", original, private=private)
                replacement = self._png(f"replacement-{private}")
                logo = self._file(f"logo-{private}", replacement, private=private, extension="png")
                self.assertTrue(source.file_url.startswith("/private/files/" if private else "/files/"))
                output = self._output(self._generate(source.file_url, company_logo=logo.file_url))
                generated = Document(BytesIO(output.get_content(encodings=[])))
                paragraphs = [paragraph.text for paragraph in generated.paragraphs]
                for expected in ("Example Operations", "Alex Morgan", "EXO", "2026-11-30", "2027-11-30"):
                    self.assertIn(expected, paragraphs)
                images = [relationship.target_part.blob for relationship in generated.part.rels.values()
                          if relationship.reltype.endswith("/image")]
                self.assertIn(replacement, images)
                self.assertEqual(Path(source.get_full_path()).read_bytes(), original)
                self.assertEqual(Path(logo.get_full_path()).read_bytes(), replacement)

    def test_endpoint_is_whitelisted_for_post_only_without_guest_access(self):
        endpoint = process.generate_document
        self.assertIn(endpoint, frappe.whitelisted)
        self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[endpoint], ["POST"])
        self.assertNotIn(endpoint, frappe.guest_methods)

    def test_default_roles_deny_ordinary_users_and_guest_before_document_processing(self):
        source = self._file("ordinary-input", self._docx("ordinary"), owner=self.other)
        before = frappe.db.count("File")
        for user in (self.other, "Guest"):
            with self.subTest(user=user):
                frappe.set_user(user)
                self.assertFalse(frappe.has_permission("Generated Documents", "create"))
                self.assertFalse(frappe.has_permission("Generated Documents", "write"))
                with patch.object(process, "process_document") as renderer:
                    with self.assertRaises(frappe.PermissionError):
                        self._generate(source.file_url)
                    renderer.assert_not_called()
                self.assertEqual(frappe.db.count("File"), before)

    def test_private_input_and_logo_require_real_file_read_permission(self):
        source = self._file("readable-input", self._docx("readable", image=True))
        foreign_source = self._file("foreign-input", self._docx("foreign"), owner=self.other)
        foreign_logo = self._file("foreign-logo", self._png("foreign-logo"), owner=self.other, extension="png")
        for blocked_file, values in (
            (foreign_source, {"input_file": foreign_source.file_url}),
            (foreign_logo, {"input_file": source.file_url, "company_logo": foreign_logo.file_url}),
        ):
            with self.subTest(file=blocked_file.name):
                self.assertFalse(frappe.has_permission("File", "read", doc=blocked_file.name))
                before = frappe.db.count("File")
                with patch.object(process, "process_document") as renderer:
                    with self.assertRaises(frappe.PermissionError):
                        self._generate(**values)
                    renderer.assert_not_called()
                self.assertEqual(frappe.db.count("File"), before)

    def test_traversal_absolute_and_remote_paths_are_rejected(self):
        source = self._file("path-input", self._docx("path checks", image=True))
        invalid = (
            "../../site_config.json", "/private/files/../../site_config.json",
            "/private/files/%2e%2e/%2e%2e/site_config.json",
            str(Path(source.get_full_path()).resolve()),
            "https://example.test/template.docx",
        )
        for field in ("input_file", "company_logo"):
            for value in invalid:
                with self.subTest(field=field, value=value):
                    before = frappe.db.count("File")
                    values = {"input_file": source.file_url, field: value}
                    with patch.object(process, "process_document") as renderer:
                        with self.assertRaises((frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError)):
                            self._generate(**values)
                        renderer.assert_not_called()
                    self.assertEqual(frappe.db.count("File"), before)

    def test_unregistered_local_blob_cannot_bypass_file_permissions(self):
        name = f"unregistered-{self.suffix}.docx"
        self._blob("private", "files", name, content=self._docx("unregistered"))
        url = f"/private/files/{name}"
        self.assertFalse(frappe.db.exists("File", {"file_url": url}))
        with patch.object(process, "process_document") as renderer:
            with self.assertRaises((frappe.PermissionError, frappe.ValidationError, frappe.DoesNotExistError)):
                self._generate(url)
            renderer.assert_not_called()

    def test_readable_file_metadata_without_an_existing_blob_is_rejected(self):
        name = f"missing-{self.suffix}.docx"
        source = frappe.get_doc({
            "doctype": "File", "file_name": name, "file_url": f"/private/files/{name}",
            "is_private": 1, "is_folder": 0, "owner": self.actor, "folder": "Home",
        })
        source.db_insert()
        self.assertTrue(source.name and frappe.db.exists("File", source.name))
        self.assertTrue(frappe.has_permission("File", "read", doc=source.name))
        self.assertFalse(Path(frappe.get_site_path("private", "files", name)).exists())
        with patch.object(process, "process_document") as renderer:
            with self.assertRaises(frappe.PermissionError):
                self._generate(source.file_url)
            renderer.assert_not_called()

    def test_symlink_outside_both_site_file_roots_is_rejected_even_with_file_metadata(self):
        original = self._docx("outside file roots")
        outside = self._blob("private", f"outside-{self.suffix}.docx", content=original)
        name = f"linked-{self.suffix}.docx"
        linked = Path(frappe.get_site_path("private", "files", name)).absolute()
        linked.parent.mkdir(parents=True, exist_ok=True)
        linked.symlink_to(outside)
        self.addCleanup(linked.unlink, missing_ok=True)
        # Simulate existing metadata for a locally changed blob. The endpoint
        # must still check its canonical path after the real File read check.
        source = frappe.get_doc({
            "doctype": "File", "file_name": name, "file_url": f"/private/files/{name}",
            "is_private": 1, "is_folder": 0, "owner": self.actor, "folder": "Home",
        })
        source.db_insert()
        self.assertTrue(source.name and frappe.db.exists("File", source.name))
        self.assertTrue(frappe.has_permission("File", "read", doc=source.name))
        with patch.object(process, "process_document") as renderer:
            with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
                self._generate(source.file_url)
            renderer.assert_not_called()
        self.assertEqual(outside.read_bytes(), original)

    def test_output_is_private_unattached_owned_by_actor_and_unreadable_to_another_user(self):
        source = self._file("private-output-input", self._docx("output permissions"))
        output = self._output(self._generate(source.file_url))
        self.assertTrue(frappe.has_permission("File", "read", doc=output.name))
        self.assertEqual(client.get("File", output.name)["owner"], self.actor)
        for user in (self.other, "Guest"):
            with self.subTest(user=user):
                frappe.set_user(user)
                self.assertFalse(frappe.has_permission("File", "read", doc=output.name))
                with self.assertRaises(frappe.PermissionError):
                    client.get("File", output.name)

    def test_second_generation_does_not_overwrite_the_first_output(self):
        original = self._docx("same source")
        source = self._file("repeated-input", original)
        first = self._output(self._generate(source.file_url, company_name="First Example Company"))
        first_bytes = Path(first.get_full_path()).read_bytes()
        second = self._output(self._generate(source.file_url, company_name="Second Example Company"))
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.file_url, second.file_url)
        first.reload()
        self.assertEqual(Path(first.get_full_path()).read_bytes(), first_bytes)
        self.assertIn("First Example Company", [p.text for p in Document(BytesIO(first_bytes)).paragraphs])
        self.assertIn("Second Example Company", [p.text for p in Document(BytesIO(second.get_content(encodings=[]))).paragraphs])
        self.assertEqual(Path(source.get_full_path()).read_bytes(), original)

    def test_custom_write_only_generator_can_create_its_own_private_output(self):
        frappe.set_user("Administrator")
        role = f"Synthetic Document Writer {self.suffix}"
        frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert()
        add_permission("Generated Documents", role)
        update_permission_property("Generated Documents", role, 0, "write", 1)
        update_permission_property("Generated Documents", role, 0, "create", 0)
        frappe.get_doc("User", self.other).add_roles(role)
        frappe.clear_cache()
        frappe.set_user(self.other)
        self.assertFalse(frappe.has_permission("Generated Documents", "create"))
        self.assertTrue(frappe.has_permission("Generated Documents", "write"))
        source = self._file("write-only-input", self._docx("write-only"), owner=self.other)
        output = self._output(self._generate(source.file_url), owner=self.other)
        self.assertTrue(frappe.has_permission("File", "read", doc=output.name))
