"""Keep referenced qualification evidence stable through ordinary File APIs."""

import frappe
from frappe import _
from frappe.utils import cint
from urllib.parse import unquote, urlsplit


CHILD_DOCTYPE = "Employee Qualification Item"
PROTECTED_FIELDS = (
    "file_url", "is_private", "file_name", "file_size", "content_hash", "is_folder", "owner",
)


def _references(file_url):
    if not file_url or not frappe.db.exists("DocType", CHILD_DOCTYPE):
        return []
    # File.before_insert normalises incoming URLs before writing content.
    # Apply that same decoding before deciding whether an URL is protected.
    file_url = unquote(file_url)
    if file_url.startswith(("http://", "https://")):
        file_url = urlsplit(file_url).path
    return frappe.get_all(
        CHILD_DOCTYPE, filters={"parenttype": "Employee", "evidence": file_url},
        fields=["parent"],
    )


def _deny():
    frappe.throw(
        _("This file is used as qualification evidence. Upload a new document and update the qualification for review instead."),
        frappe.PermissionError,
    )


def validate_qualification_evidence_file(file, method=None):
    if frappe.flags.in_uninstall or file.is_new():
        return
    old = file.get_doc_before_save()
    if not old:
        return
    references = _references(old.file_url)
    if not references:
        return
    # File.__init__ uses b"" for ordinary database loads; only nonempty new
    # content is an attempted replacement during a metadata save.
    if file.get("content"):
        _deny()
    for field in PROTECTED_FIELDS:
        before = old.get(field)
        after = file.get(field)
        if field in {"is_private", "is_folder", "file_size"}:
            before, after = cint(before), cint(after)
        if (before or "") != (after or ""):
            _deny()
    link_fields = ("attached_to_doctype", "attached_to_name", "attached_to_field")
    if all((old.get(field) or "") == (file.get(field) or "") for field in link_fields):
        return
    # An upload is saved privately first. The own-profile endpoint links it only
    # after the pending row has been inserted, in the same transaction.
    if (
        not old.get("attached_to_doctype") and not old.get("attached_to_name")
        and file.get("attached_to_doctype") == "Employee"
        and file.get("attached_to_name") in {row.parent for row in references}
        and file.get("attached_to_field") == "qualifications"
    ):
        return
    _deny()


class QualificationEvidenceFileMixin:
    def before_insert(self):
        # File.before_insert can write bytes before before_validate runs. A new
        # normal content upload starts without a URL and safely deduplicates in
        # Frappe; callers must not choose an existing evidence URL themselves.
        if not frappe.flags.in_uninstall and _references(self.get("file_url")):
            _deny()
        return super().before_insert()

    def validate(self):
        # Core File.validate handles privacy changes by moving files on disk.
        validate_qualification_evidence_file(self)
        return super().validate()

    def save_file(self, *args, **kwargs):
        # Protect direct save_file(overwrite=True) as well as normal Doc saves.
        # Fresh uploads enter here with no file_url; Frappe then allocates or
        # safely deduplicates their bytes before the pending row is attached.
        if not frappe.flags.in_uninstall and _references(self.get("file_url")):
            _deny()
        return super().save_file(*args, **kwargs)

    def on_trash(self):
        if not frappe.flags.in_uninstall and _references(self.get("file_url")):
            _deny()
        return super().on_trash()
