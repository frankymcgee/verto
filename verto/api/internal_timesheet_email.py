"""One durable PDF email for the exact batch of an internal approval."""

from __future__ import annotations

import copy
import json
import re
from contextlib import contextmanager
from functools import partial
from html import escape

import frappe
from frappe.utils import cint

from verto.api import automate


AUDIT_DOCTYPE = "Verto Internal Timesheet Approval"
MAX_TIMESHEETS = 200
MAX_EMAIL_RECIPIENTS = 100
SETTINGS_FIELDS = (
    "email_header_image", "image_alt_text", "bcc_email_list",
    "email_recipients", "reply_to_email", "footer_html",
)
MISSING_RECIPIENTS = "No email recipients are configured in Verto Mobile Settings."


def _settings_snapshot():
    settings = automate.get_verto_mobile_email_settings()
    return {field: copy.deepcopy(settings.get(field)) for field in SETTINGS_FIELDS}


def _audit_names(audit):
    names = json.loads(audit.timesheet_names)
    if (not isinstance(names, list) or not names or len(names) > MAX_TIMESHEETS
            or any(not isinstance(name, str) or not name.strip() for name in names)
            or len(set(names)) != len(names)):
        raise ValueError("The approval does not contain a valid Timesheet batch.")
    return set(names)


def _validate_snapshot(audit, snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("version") != 1:
        raise ValueError("The verified Timesheet email snapshot is invalid.")
    documents = snapshot.get("timesheets")
    if not isinstance(documents, list) or not documents or len(documents) > MAX_TIMESHEETS:
        raise ValueError("The verified Timesheet email snapshot has no valid batch.")
    names = []
    for doc in documents:
        if (not isinstance(doc, dict) or doc.get("doctype") != "Timesheet"
                or not isinstance(doc.get("name"), str) or not doc["name"].strip()
                or cint(doc.get("docstatus")) not in {0, 1}
                or cint(doc.get("internal_approved")) != 1
                or not audit.get("signature")
                or doc.get("approved_signature") != audit.signature
                or doc.get("employee_approved") != audit.approved_by
                or doc.get("employee_approval_name") != audit.signer_name):
            raise ValueError("A frozen Timesheet does not match this internal approval.")
        names.append(doc["name"])
    if len(set(names)) != len(names) or set(names) != _audit_names(audit):
        raise ValueError("The email snapshot does not match the exact approved Timesheet batch.")
    settings = snapshot.get("email_settings")
    if not isinstance(settings, dict) or any(field not in settings for field in SETTINGS_FIELDS):
        raise ValueError("The verified Timesheet email settings snapshot is invalid.")
    for field in ("email_recipients", "bcc_email_list"):
        if (not isinstance(settings[field], list)
                or any(not isinstance(value, str) or not value.strip() for value in settings[field])):
            raise ValueError("The verified Timesheet email recipients are invalid.")
    return documents, frappe._dict(settings)


def _schedule(approval_name):
    frappe.db.after_commit.add(partial(_enqueue, approval_name))


def _enqueue(approval_name):
    try:
        frappe.enqueue(
            "verto.api.internal_timesheet_email.prepare_approval_email",
            queue="long", timeout=1800, deduplicate=True,
            job_id=f"internal-timesheet-email-{approval_name}", approval_name=approval_name,
        )
        # Frappe may return None for accepted deferred work; it is not failure.
        return True
    except Exception:
        # The committed Pending audit is recovered by the scheduler. A Redis
        # outage must not make a successfully signed batch appear to have failed.
        frappe.log_error(title="Verified Timesheet email could not be scheduled", message=frappe.get_traceback())
        return False


def queue_approval_email(audit, docs):
    """Freeze approved documents and register preparation after signing commits."""
    snapshot = {
        "version": 1,
        "timesheets": [doc.as_dict() for doc in sorted(docs, key=lambda doc: doc.name)],
        "email_settings": _settings_snapshot(),
    }
    # Round-trip before validating/storing so later in-memory edits cannot change
    # approved hours, notes or signatures. Frappe accepts the serialized dates.
    frozen = json.loads(json.dumps(snapshot, default=str))
    _, settings = _validate_snapshot(audit, frozen)
    configured = bool(settings.email_recipients)
    status = "Pending" if configured else "Not Configured"
    audit.db_set({
        "email_snapshot": json.dumps(frozen), "email_status": status,
        "email_recipients": "\n".join(settings.email_recipients),
        "email_error": "" if configured else MISSING_RECIPIENTS,
    })
    if configured:
        _schedule(audit.name)
    return {
        "status": status,
        "message": ("The verified timesheet PDFs are being prepared for one email to the configured recipients."
                    if configured else "The timesheets are verified, but no confirmation email was queued. " + MISSING_RECIPIENTS),
    }


@contextmanager
def _system_user():
    user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        yield
    finally:
        frappe.set_user(user)


def _attachment_name(doc, index):
    label = "_".join(str(doc.get(field) or "") for field in (
        "custom_sunday_date", "project_name", "employee_name", "name",
    ))
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", label).strip("-._") or "Timesheet"
    # The batch index keeps even long/truncated or non-ASCII names distinct.
    return f"{index:03d}_{safe[:170]}.pdf"


def _summary(values):
    labels = sorted({str(value) for value in values if value})
    result = ", ".join(escape(label) for label in labels[:5])
    if len(labels) > 5:
        result += f" and {len(labels) - 5} more"
    return result or "Not specified"


def _email_body(audit, documents):
    projects = _summary(doc.get("project_name") or doc.get("parent_project") for doc in documents)
    weeks = _summary(
        f"{doc.get('custom_monday_date')} to {doc.get('custom_sunday_date')}"
        for doc in documents if doc.get("custom_monday_date") and doc.get("custom_sunday_date")
    )
    return (
        f"<p><strong>{len(documents)}</strong> weekly timesheets were internally verified by "
        f"<strong>{escape(str(audit.signer_name))}</strong>.</p>"
        f"<p><strong>Approved:</strong> {escape(str(audit.approved_at))}<br>"
        f"<strong>Projects:</strong> {projects}<br><strong>Weeks:</strong> {weeks}</p>"
        "<p>Each verified timesheet is attached as a Weekly Timesheet PDF, "
        "with the internal signature and the hours recorded when this batch was approved.</p>"
    )


def prepare_approval_email(approval_name):
    """Prepare all frozen PDFs and one Email Queue entry in one transaction."""
    with _system_user():
        audit = frappe.get_doc(AUDIT_DOCTYPE, approval_name, for_update=True)
        if audit.get("email_queue") or audit.get("email_status") != "Pending":
            return
        savepoint = "internal_timesheet_email_prepare"
        frappe.db.savepoint(savepoint)
        try:
            documents, settings = _validate_snapshot(audit, json.loads(audit.email_snapshot))
            if not settings.email_recipients:
                raise ValueError(MISSING_RECIPIENTS)
            # Frappe splits larger recipient lists into background jobs and
            # returns no queue document, even with delayed=True. Keep one
            # transactional queue entry for this approval instead.
            if len(settings.email_recipients) > MAX_EMAIL_RECIPIENTS:
                raise ValueError(
                    "The confirmation email has more than 100 recipients. Reduce "
                    "Verto Mobile Settings.email_recipients to 100 or fewer recipients and retry."
                )
            from frappe.www.printview import cast_client_values

            attachments = []
            for index, snapshot in enumerate(sorted(documents, key=lambda doc: doc["name"]), 1):
                doc = frappe.get_doc(copy.deepcopy(snapshot))
                # JSON preserves values, while the print format also needs
                # Date/Datetime/Time/numeric types restored using Frappe's
                # own conversion for supplied print documents.
                cast_client_values(doc)
                pdf = frappe.get_print(
                    "Timesheet", doc.name, doc=doc,
                    print_format=automate.WEEKLY_TIMESHEET_PRINT_FORMAT, as_pdf=True,
                )
                if not isinstance(pdf, bytes) or not pdf.startswith(b"%PDF-"):
                    raise ValueError(f"Weekly Timesheet PDF could not be generated for {doc.name}.")
                attachments.append({"fname": _attachment_name(snapshot, index), "fcontent": pdf,
                                    "content_type": "application/pdf"})
            queue = frappe.sendmail(
                recipients=settings.email_recipients,
                subject=f"Internally Verified Timesheets - {len(documents)} Timesheets - {audit.name}",
                message=automate.build_email_body(_email_body(audit, documents), settings),
                attachments=attachments, delayed=True, add_unsubscribe_link=0,
                reference_doctype=AUDIT_DOCTYPE, reference_name=audit.name,
                **automate.get_sendmail_options(settings),
            )
            if not queue or not queue.name:
                raise ValueError("The verified Timesheet email was not added to Email Queue.")
            audit.db_set({"email_status": "Queued", "email_queue": queue.name, "email_error": ""})
        except Exception as exc:
            frappe.db.rollback(save_point=savepoint)
            audit.db_set({"email_status": "Failed", "email_queue": None, "email_error": str(exc)[:4000]})
            frappe.log_error(title="Verified Timesheet PDF/email preparation failed", message=frappe.get_traceback())


def reconcile_approval_emails():
    """Recover committed approval batches whose preparation was not enqueued."""
    with _system_user():
        rows = frappe.get_all(
            AUDIT_DOCTYPE, filters={"email_status": "Pending"}, fields=["name"],
            order_by="modified asc", limit_page_length=25,
        )
        for row in rows:
            _enqueue(row.name)


@frappe.whitelist(methods=["POST"])
def retry_approval_email(approval_name):
    """Retry failed PDF preparation using the approval's original documents."""
    from verto.api.internal_timesheet_approval import require_approver

    require_approver()
    audit = frappe.get_doc(AUDIT_DOCTYPE, approval_name, for_update=True)
    audit.check_permission("read")
    if audit.get("email_queue"):
        return {"status": "Queued", "email_queue": audit.email_queue,
                "message": "This approval already has an email. Check or retry delivery through its Email Queue entry."}
    if audit.get("email_status") not in {"Failed", "Not Configured"}:
        return {"status": audit.get("email_status") or "Not Requested",
                "message": "This approval has no failed email preparation to retry."}
    snapshot = json.loads(audit.email_snapshot)
    _validate_snapshot(audit, snapshot)
    snapshot["email_settings"] = _settings_snapshot()
    _, settings = _validate_snapshot(audit, snapshot)
    configured = bool(settings.email_recipients)
    status = "Pending" if configured else "Not Configured"
    audit.db_set({
        "email_snapshot": json.dumps(snapshot, default=str), "email_status": status,
        "email_recipients": "\n".join(settings.email_recipients),
        "email_error": "" if configured else MISSING_RECIPIENTS,
    })
    if configured:
        _schedule(audit.name)
    return {"status": status, "message": (
        "The original verified timesheet PDFs will be prepared using the current email settings."
        if configured else MISSING_RECIPIENTS)}
