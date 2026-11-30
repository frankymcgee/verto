"""Narrow self-service access to the signed-in employee's credentials.

Employee and Skill permissions are deliberately not widened. A mobile employee
may read this explicit projection and append a pending row to their own active
profile; all verification continues through the Employee review workflow.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import PurePath
from urllib.parse import quote

import frappe
from frappe import _
from frappe.core.api.file import get_max_file_size
from frappe.utils import cint, date_diff, getdate, today

from verto.api import qualifications as credentials
from verto.api.mobile.profile import get_user_employee, require_login
from verto.api.mobilisation import mobile_inductions


ALLOWED_FIELDS = frozenset((
    "qualification", "certificate_number", "issuing_authority", "issue_date",
    "expiry_date", "does_not_expire", "evidence", "notes",
))
RECORD_FIELDS = (
    "name", "qualification", "qualification_category", "certificate_number",
    "issuing_authority", "issue_date", "expiry_date", "does_not_expire", "evidence",
    "verification_status", "validity_status", "verified_by", "verified_on",
    "is_current", "notes", "renewal_of",
)
SKILL_FIELDS = (
    "name", "skill_name", "qualification_category", "requires_evidence", "has_expiry",
    "default_validity_months", "expiry_warning_days",
)
EVIDENCE_EXTENSIONS = frozenset(("pdf", "png", "jpg", "jpeg", "webp"))
RECEIPT_DOCTYPE = "Verto Offline Receipt"


def _no_store():
    frappe.local.response_headers["Cache-Control"] = "no-store"


def _employee(*, for_write=False):
    require_login()
    _no_store()
    employee_name = get_user_employee()
    if not employee_name:
        if for_write:
            frappe.throw(_("Your account is not linked to an Employee profile."), frappe.PermissionError)
        return None
    employee = frappe.get_doc("Employee", employee_name, for_update=for_write)
    # Recheck the link on the locked document: a concurrent HR reassignment must
    # never give a former account access to another employee's evidence.
    if employee.user_id != frappe.session.user:
        frappe.throw(_("This Employee profile is not linked to your account."), frappe.PermissionError)
    if for_write and employee.status != "Active":
        frappe.throw(_("Only active employees can submit qualifications."), frappe.PermissionError)
    if not employee.meta.has_field(credentials.QUALIFICATIONS_FIELD):
        if for_write:
            frappe.throw(_("Qualifications are not configured for this site."), frappe.ValidationError)
        return employee
    return employee


def _upload_options():
    extensions = EVIDENCE_EXTENSIONS
    configured = frappe.get_system_settings("allowed_file_extensions") or ""
    if configured.strip():
        extensions = extensions.intersection(
            extension.strip().lstrip(".").lower() for extension in configured.splitlines()
        )
    return {"max_file_size": get_max_file_size(), "allowed_extensions": sorted(extensions)}


def _options():
    # Skill itself is HR-only. Expose only qualification-enabled catalogue
    # entries after resolving the session's own employee, never arbitrary Skills.
    rows = frappe.get_all(
        "Skill", filters={"is_qualification": 1}, fields=list(SKILL_FIELDS),
        order_by="skill_name asc, name asc",
    )
    inductions = mobile_inductions()
    return [
        dict(
            row, label=row.skill_name or row.name,
            induction=_induction_label(inductions.get(row.name)),
            requires_evidence=1 if row.name in inductions else row.requires_evidence,
        )
        for row in rows if row.name not in inductions or cint(inductions[row.name].enabled)
    ]


def _induction_label(requirement):
    if not requirement:
        return None
    if requirement.site:
        return f"{requirement.customer} · {requirement.site}"
    return _("Customer-wide: {0}").format(requirement.customer)


def _record(row, rules=None):
    result = {field: row.get(field) for field in RECORD_FIELDS}
    result["verification_status"] = row.get("verification_status") or "Pending Verification"
    result["pending_renewal"] = bool(
        row.get("renewal_of") and result["verification_status"] == "Pending Verification"
    )
    result["days_until_expiry"] = (
        date_diff(row.expiry_date, today())
        if row.get("expiry_date") and not cint(row.get("does_not_expire")) else None
    )
    result["expiry_warning_days"] = rules.expiry_warning_days if rules else 60
    if rules:
        result["validity_status"] = credentials.calculate_validity_status(
            is_current=bool(cint(row.get("is_current"))),
            does_not_expire=bool(cint(row.get("does_not_expire"))),
            has_expiry=rules.has_expiry, expiry_date=row.get("expiry_date"),
            warning_days=rules.expiry_warning_days,
        )
    # Browser links go through the same ownership boundary even for evidence
    # uploaded by HR staff; no Employee read permission is granted globally.
    result["evidence_url"] = (
        "/api/method/verto.api.mobile.qualifications.download_my_qualification_evidence"
        f"?row_name={quote(row.name, safe='')}" if row.get("evidence") else None
    )
    return result


@frappe.whitelist(methods=["GET"])
def get_my_qualifications():
    employee = _employee()
    result = {"employee": None, "records": [], "options": [], "can_submit": False, **_upload_options()}
    if not employee:
        return result
    result["employee"] = {field: employee.get(field) for field in ("name", "employee_name", "status")}
    if not employee.meta.has_field(credentials.QUALIFICATIONS_FIELD):
        return result
    rows = employee.get(credentials.QUALIFICATIONS_FIELD) or []
    rules = credentials._get_rules(row.qualification for row in rows if row.qualification)
    inductions = mobile_inductions()
    result["records"] = [
        dict(_record(row, rules.get(row.qualification)), induction=_induction_label(inductions.get(row.qualification)))
        for row in rows
    ]
    result["can_submit"] = employee.status == "Active"
    if result["can_submit"]:
        result["options"] = _options()
    return result


def _request_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", value):
        frappe.throw(_("A valid submission ID is required. Please reopen the form."), frappe.ValidationError)
    return value


def _submission_key(employee, request_id):
    return hashlib.sha256(f"{frappe.session.user}\0{employee.name}\0{request_id}".encode()).hexdigest()


def _parse_values(data):
    if isinstance(data, str):
        if len(data) > 16000:
            frappe.throw(_("Qualification details are too long."), frappe.ValidationError)
        try:
            data = json.loads(data)
        except (ValueError, TypeError):
            frappe.throw(_("Invalid qualification details."), frappe.ValidationError)
    if not isinstance(data, dict):
        frappe.throw(_("Invalid qualification details."), frappe.ValidationError)
    if set(data) - ALLOWED_FIELDS:
        frappe.throw(_("Only qualification details can be submitted from My Profile."), frappe.PermissionError)
    values = {}
    for field in ALLOWED_FIELDS - {"does_not_expire"}:
        value = data.get(field)
        if value is None:
            values[field] = None
            continue
        limit = 4000 if field == "notes" else 2048 if field == "evidence" else 140
        if not isinstance(value, str) or len(value) > limit:
            frappe.throw(_("Invalid or overly long qualification field: {0}").format(field), frappe.ValidationError)
        values[field] = value.strip() or None
    flag = data.get("does_not_expire", 0)
    if flag not in (0, 1, "0", "1", False, True):
        frappe.throw(_("Invalid expiry selection."), frappe.ValidationError)
    values["does_not_expire"] = cint(flag)
    if not values["qualification"]:
        frappe.throw(_("Select a qualification or competency."), frappe.ValidationError)
    for field in ("issue_date", "expiry_date"):
        value = values[field]
        if value:
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                    raise ValueError
                values[field] = getdate(value).isoformat()
            except (ValueError, TypeError):
                frappe.throw(_("Enter a valid {0}.").format(field.replace("_", " ")), frappe.ValidationError)
    if values["issue_date"] and values["issue_date"] > today():
        frappe.throw(_("The issue date cannot be in the future."), frappe.ValidationError)
    if values["issue_date"] and values["expiry_date"] and values["expiry_date"] < values["issue_date"]:
        frappe.throw(_("The expiry date cannot be before the issue date."), frappe.ValidationError)
    return values


def _owned_evidence(file_url):
    if not file_url:
        return None
    if not file_url.startswith("/private/files/") or "?" in file_url or "#" in file_url:
        frappe.throw(_("Upload a private evidence document using this form."), frappe.PermissionError)
    name = frappe.db.get_value(
        "File", {"file_url": file_url, "owner": frappe.session.user, "is_private": 1,
                 "attached_to_doctype": ["is", "not set"], "attached_to_name": ["is", "not set"]}, "name",
    )
    if not name:
        frappe.throw(_("The evidence file does not belong to your account."), frappe.PermissionError)
    file = frappe.get_doc("File", name, for_update=True)
    if (file.owner != frappe.session.user or not cint(file.is_private) or file.file_url != file_url
            or file.attached_to_doctype or file.attached_to_name or file.is_folder):
        frappe.throw(_("Upload a new evidence file for this submission."), frappe.PermissionError)
    options = _upload_options()
    _filename(file.file_name, options["allowed_extensions"])
    if not cint(file.file_size) or cint(file.file_size) > options["max_file_size"]:
        frappe.throw(_("The evidence file is empty or exceeds the site's upload limit."), frappe.ValidationError)
    return file


@frappe.whitelist(methods=["POST"])
def submit_qualification(data, request_id):
    """Append one pending row; never accept parent, audit, or current-row edits."""
    require_login()
    request_id = _request_id(request_id)
    values = _parse_values(data)
    employee = _employee(for_write=True)
    submission_key = _submission_key(employee, request_id)
    rows = employee.get(credentials.QUALIFICATIONS_FIELD) or []
    # The parent row lock serializes concurrent requests. Replays return the
    # saved record even after review, and cannot alter a previous submission.
    for row in rows:
        if row.get("mobile_request_id") == submission_key:
            rules = credentials._get_rules([row.qualification]).get(row.qualification)
            induction = mobile_inductions().get(row.qualification)
            return {"record": dict(_record(row, rules), induction=_induction_label(induction)), "created": False}

    rules = credentials._get_rules([values["qualification"]]).get(values["qualification"])
    if not rules or not rules.is_qualification:
        frappe.throw(_("Choose an available qualification or competency."), frappe.ValidationError)
    current = next((row for row in rows if row.qualification == rules.name and cint(row.is_current)), None)
    if any(row.qualification == rules.name and row.get("verification_status") == "Pending Verification" for row in rows):
        frappe.throw(_("This qualification already has a submission awaiting verification."), frappe.ValidationError)
    induction = mobile_inductions().get(rules.name)
    if induction and not cint(induction.enabled):
        frappe.throw(_("This induction is no longer available for submission."), frappe.ValidationError)
    if (rules.requires_evidence or induction) and not values.get("evidence"):
        frappe.throw(_("Upload the certificate or supporting evidence."), frappe.ValidationError)
    file = _owned_evidence(values.get("evidence"))
    row = employee.append(credentials.QUALIFICATIONS_FIELD, {
        **values, "verification_status": "Pending Verification", "verified_by": None,
        "verified_on": None, "is_current": 0 if current else 1,
        "mobile_request_id": submission_key, "renewal_of": current.name if current else None,
    })
    credentials._apply_expiry_defaults(row, rules)
    if rules.has_expiry and not cint(row.does_not_expire) and not row.expiry_date:
        frappe.throw(_("Enter an expiry date or select Does not expire."), frappe.ValidationError)
    # This bypass is intentionally limited to appending the allowlisted row to
    # the locked session-owned document. No caller-supplied Employee fields,
    # existing rows, permissions or verification flags are accepted.
    employee.save(ignore_permissions=True)
    if file:
        file.attached_to_doctype = "Employee"
        file.attached_to_name = employee.name
        file.attached_to_field = credentials.QUALIFICATIONS_FIELD
        file.save(ignore_permissions=True)
    return {"record": dict(_record(row, rules), induction=_induction_label(induction)), "created": True}


def _filename(value, allowed_extensions):
    if (not isinstance(value, str) or not value.strip() or len(value) > 140
            or any(character in value for character in ("/", "\\"))
            or any(ord(character) < 32 or ord(character) == 127 for character in value)):
        frappe.throw(_("Invalid evidence filename."), frappe.ValidationError)
    value = value.strip()
    if PurePath(value).suffix.lower().lstrip(".") not in allowed_extensions:
        frappe.throw(_("Upload an allowed PDF or image file."), frappe.ValidationError)
    return value


@frappe.whitelist(methods=["POST"])
def upload_qualification_evidence(request_id, file_name=None):
    require_login()
    request_id = _request_id(request_id)
    employee = _employee(for_write=True)
    options = _upload_options()
    uploaded = frappe.request.files.get("file")
    if not uploaded:
        frappe.throw(_("Select an evidence file to upload."), frappe.ValidationError)
    filename = _filename(file_name or uploaded.filename, options["allowed_extensions"])
    content = uploaded.stream.read(options["max_file_size"] + 1)
    if not content or len(content) > options["max_file_size"]:
        frappe.throw(_("The evidence file is empty or exceeds the site's upload limit."), frappe.ValidationError)
    content_hash = hashlib.sha256(filename.encode() + b"\0" + content).hexdigest()
    receipt_name = "qualification-evidence-" + hashlib.sha256(
        f"{_submission_key(employee, request_id)}\0{content_hash}".encode()
    ).hexdigest()
    if frappe.db.exists(RECEIPT_DOCTYPE, receipt_name):
        receipt = frappe.get_doc(RECEIPT_DOCTYPE, receipt_name)
        if receipt.user != frappe.session.user:
            frappe.throw(_("This upload belongs to another user."), frappe.PermissionError)
        result = json.loads(receipt.result_json)
        if frappe.db.exists("File", result["name"]):
            return result
        frappe.throw(_("The previous upload is no longer available. Select the file again."), frappe.ValidationError)
    file = frappe.get_doc({
        "doctype": "File", "file_name": filename, "content": content, "is_private": 1,
    }).insert(ignore_permissions=True)
    result = {"name": file.name, "file_name": file.file_name, "file_url": file.file_url}
    frappe.get_doc({
        "doctype": RECEIPT_DOCTYPE, "receipt_id": receipt_name, "receipt_type": "qualification-evidence",
        "user": frappe.session.user, "target_doctype": "Employee", "target_name": employee.name,
        "result_json": json.dumps(result),
    }).insert(ignore_permissions=True)
    return result


@frappe.whitelist(methods=["GET"])
def download_my_qualification_evidence(row_name):
    employee = _employee()
    row = next((row for row in (employee.get(credentials.QUALIFICATIONS_FIELD) or []) if row.name == row_name), None) if employee else None
    if not row or not row.evidence:
        frappe.throw(_("Evidence was not found on your Employee profile."), frappe.PermissionError)
    # The stored row link alone is not sufficient: require a real File already
    # attached to the same employee, so malformed legacy links cannot disclose
    # an unrelated employee's private evidence.
    name = frappe.db.get_value("File", {
        "file_url": row.evidence, "attached_to_doctype": "Employee", "attached_to_name": employee.name,
    }, "name")
    if not name:
        frappe.throw(_("This evidence is unavailable. Please contact your administrator."), frappe.PermissionError)
    file = frappe.get_doc("File", name)
    if (file.is_folder or file.file_url != row.evidence
            or file.attached_to_doctype != "Employee" or file.attached_to_name != employee.name
            or not file.file_url or not file.file_url.startswith(("/files/", "/private/files/"))):
        frappe.throw(_("This evidence is not a local document."), frappe.PermissionError)
    frappe.local.response.filename = file.file_name
    # Frappe otherwise decodes even some binary documents as Windows text.
    frappe.local.response.filecontent = file.get_content(encodings=[])
    frappe.local.response.type = "download"
    frappe.local.response.display_content_as = "attachment"
