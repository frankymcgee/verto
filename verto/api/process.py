from io import BytesIO
from pathlib import Path
from urllib.parse import unquote
from uuid import uuid4

import frappe
from frappe import _
from docx.image.image import Image

from verto.utils.word_processing import process_document


def _deny_file():
    frappe.throw(
        _("The selected file is unavailable or you do not have permission to read it."),
        frappe.PermissionError,
    )


def _readable_local_file(file_url):
    """Resolve an Attach URL through a readable File and this site's file root."""
    if not isinstance(file_url, str):
        _deny_file()
    file_url = unquote(file_url.strip())
    if file_url.startswith(("files/", "private/files/")):
        file_url = "/" + file_url
    if (
        not file_url.startswith(("/files/", "/private/files/"))
        or any(part in (".", "..") for part in file_url.split("/"))
        or any(character in file_url for character in ("\\", "\x00", "?", "#"))
    ):
        _deny_file()

    names = frappe.get_list(
        "File", filters={"file_url": file_url, "is_folder": 0},
        pluck="name", limit_page_length=0,
    )
    for name in names:
        file = frappe.get_doc("File", name)
        if not file.has_permission("read"):
            continue
        is_private = file_url.startswith("/private/files/")
        if bool(file.is_private) != is_private:
            _deny_file()
        root = Path(frappe.get_site_path("private" if is_private else "public", "files")).resolve()
        try:
            path = Path(file.get_full_path()).resolve(strict=True)
        except (OSError, RuntimeError):
            _deny_file()
        if not path.is_file() or not path.is_relative_to(root):
            _deny_file()
        return path
    _deny_file()


@frappe.whitelist(methods=["POST"])
def generate_document(input_file, company_name, managing_director, company_logo, replacement_id, abbreviation, publish_date, review_date):
    # The form calls this before saving both new and existing records. This
    # operation creates an owned File, not a Generated Documents parent record.
    if frappe.session.user == "Guest" or not (
        frappe.has_permission("Generated Documents", "create")
        or frappe.has_permission("Generated Documents", "write")
    ):
        frappe.throw(_("You do not have permission to generate documents."), frappe.PermissionError)

    input_file_path = _readable_local_file(input_file)
    if input_file_path.suffix.lower() != ".docx":
        frappe.throw(_("Select a DOCX template."), frappe.ValidationError)

    image_replacements = {}
    if company_logo:
        company_logo_path = _readable_local_file(company_logo)
        if not isinstance(replacement_id, str) or not replacement_id.strip():
            frappe.throw(_("Provide the image replacement identifier."), frappe.ValidationError)
        try:
            Image.from_file(str(company_logo_path))
        except Exception:
            frappe.throw(_("The company logo must be a supported image file."), frappe.ValidationError)
        image_replacements[replacement_id] = str(company_logo_path)

    merge_fields = {
        "company_name": company_name,
        "managing_director": managing_director,
        "abbreviation": abbreviation,
        "publish_date": publish_date,
        "review_date": review_date,
    }

    output = BytesIO()
    process_document(str(input_file_path), output, merge_fields, image_replacements)

    # Let File perform its normal permission checks, privacy, safe naming and
    # storage lifecycle. A random name avoids overwriting an earlier generation;
    # Frappe may safely deduplicate byte-identical content. The parent name is
    # unavailable before_save, so do not invent an attachment to the user's email.
    file_doc = frappe.get_doc({
        "doctype": "File",
        "file_name": f"generated_{uuid4().hex}.docx",
        "content": output.getvalue(),
        "is_private": 1,
    }).insert()
    return {"url": file_doc.file_url}
