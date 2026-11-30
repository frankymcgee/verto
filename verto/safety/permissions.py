"""Preserve record ownership for safety forms with owner-scoped self-service."""

import frappe
from frappe import _


def validate_record_owner(doc, method=None):
    """Reject ownership changes without changing employee or reviewer policy.

    Frappe assigns ordinary new documents to the session user. Existing-document
    APIs can receive a modified owner before their permission check, so compare
    against the stored document before allowing the save to complete.
    """
    if doc.is_new():
        return

    previous = doc.get_doc_before_save()
    previous_owner = (
        previous.get("owner")
        if previous is not None
        else frappe.db.get_value(doc.doctype, doc.name, "owner")
    )
    if previous_owner is None or doc.get("owner") != previous_owner:
        frappe.throw(
            _("The owner of this safety record cannot be changed."),
            frappe.PermissionError,
        )
