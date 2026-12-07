"""Safety module roles and owner-scoped self-service."""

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


WHS_ADVISOR_ROLE = "WHS Advisor - Internal"


def is_whs_advisor(user):
    return bool(user and user != "Guest" and WHS_ADVISOR_ROLE in frappe.get_roles(user))


def ensure_whs_advisor_permissions():
    if not frappe.db.exists("Role", WHS_ADVISOR_ROLE):
        frappe.get_doc({
            "doctype": "Role",
            "role_name": WHS_ADVISOR_ROLE,
            "desk_access": 1,
            "is_custom": 1,
        }).insert(ignore_permissions=True)

    safety_doctypes = frappe.get_all(
        "DocType", filters={"module": "Safety", "custom": 0, "istable": 0}, pluck="name"
    )
    if not safety_doctypes:
        return

    # Custom rules replace the shipped DocPerm rows for their entire DocType.
    custom_permissions = frappe.get_all(
        "Custom DocPerm",
        filters={"parent": ["in", safety_doctypes]},
        fields=["name", "parent", "role", "permlevel", "if_owner", "read"],
    )
    advisor_rows = {
        row.parent: row
        for row in custom_permissions
        if row.role == WHS_ADVISOR_ROLE and not row.permlevel and not row.if_owner
    }
    for doctype in sorted({row.parent for row in custom_permissions}):
        row = advisor_rows.get(doctype)
        if row is None:
            frappe.get_doc({
                "doctype": "Custom DocPerm",
                "parent": doctype,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": WHS_ADVISOR_ROLE,
                "read": 1,
            }).insert(ignore_permissions=True)
        elif not row.read:
            frappe.db.set_value("Custom DocPerm", row.name, "read", 1)
