"""Day-based asset allocations for the annual Planner."""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from verto.api.planner_realtime import can_subscribe

DOCTYPE = "Verto Asset Allocation"
UNAVAILABLE_STATUSES = ("Sold", "Scrapped", "Cancelled", "Work In Progress", "In Maintenance", "Out of Order")
EDITABLE_FIELDS = ("allocation_type", "project", "task", "site", "start_date", "end_date", "notes")


def validate_allocation(doc):
    previous = doc.get_doc_before_save()
    if previous and previous.asset != doc.asset:
        frappe.throw(_("The asset on an allocation cannot be changed."))
    if not doc.start_date or not doc.end_date or getdate(doc.end_date) < getdate(doc.start_date):
        frappe.throw(_("Enter an end date on or after the start date."))
    asset = frappe.get_doc("Asset", doc.asset)
    asset.check_permission("read")
    # Serialize all writes for a unit. The overlap query is also a locking read
    # so it sees commits made while this transaction waited for the asset row.
    asset_state = frappe.db.get_value("Asset", doc.asset, ["company", "status", "docstatus"],
                                     as_dict=True, for_update=True)
    doc.company = asset_state.company
    if doc.status == "Cancelled":
        return
    if doc.allocation_type == "Booking":
        if asset_state.docstatus != 1 or asset_state.status in UNAVAILABLE_STATUSES:
            frappe.throw(_("This asset is not available to book."))
        if not doc.project:
            frappe.throw(_("Select a project for this booking."))
        project = frappe.get_doc("Project", doc.project)
        project.check_permission("read")
        if project.company != doc.company:
            frappe.throw(_("The project and asset must belong to the same company."))
        if doc.task:
            task = frappe.get_doc("Task", doc.task)
            task.check_permission("read")
            if task.project != doc.project:
                frappe.throw(_("Select a task belonging to the selected project."))
    else:
        doc.project = None
        doc.task = None
    if doc.site:
        frappe.get_doc("Shift Location", doc.site).check_permission("read")

    overlap = frappe.db.get_value(DOCTYPE, {
        "asset": doc.asset,
        "name": ["!=", doc.name or ""],
        "status": "Active",
        "start_date": ["<=", doc.end_date],
        "end_date": [">=", doc.start_date],
    }, "name", for_update=True)
    if overlap:
        frappe.throw(_("This asset already has an allocation or availability block during those dates."))


@frappe.whitelist(methods=["GET"])
def get_year(company, start_date, end_date):
    if not can_subscribe() or not frappe.has_permission(DOCTYPE, "read") or not frappe.has_permission("Asset", "read"):
        frappe.throw(_("You do not have permission to view asset allocations."), frappe.PermissionError)
    frappe.get_doc("Company", company).check_permission("read")
    start, end = getdate(start_date), getdate(end_date)
    if end < start or (end - start).days > 365:
        frappe.throw(_("Select a date range of up to one year."))

    assets = frappe.get_list("Asset", filters={"company": company, "docstatus": 1},
                            fields=["name", "asset_name", "asset_category", "status"],
                            order_by="asset_name asc, name asc", limit_page_length=0)
    allocations = frappe.get_list(DOCTYPE, filters={
        "company": company,
        "asset": ["in", [asset.name for asset in assets]],
        "status": "Active",
        "start_date": ["<=", end],
        "end_date": [">=", start],
    }, fields=["name", "asset", "allocation_type", "project", "task", "site",
               "start_date", "end_date", "notes", "modified"], limit_page_length=0) if assets else []
    # Keep historical bars for units with allocations in the displayed year.
    allocated = {row.asset for row in allocations}
    return {
        "assets": [asset for asset in assets if asset.name in allocated or asset.status not in ("Sold", "Scrapped")],
        "allocations": allocations,
        "can_create": frappe.has_permission(DOCTYPE, "create"),
        "can_write": frappe.has_permission(DOCTYPE, "write"),
    }


@frappe.whitelist(methods=["POST"])
def save_allocation(values, name=None, expected_modified=None, cancel=False):
    if not can_subscribe():
        frappe.throw(_("You do not have permission to access the Planner."), frappe.PermissionError)
    values = frappe.parse_json(values)
    if not isinstance(values, dict):
        frappe.throw(_("Invalid allocation details."))
    if name:
        doc = frappe.get_doc(DOCTYPE, name)
        doc.check_permission("write")
        # Use the same lock order as the controller to prevent conflicting
        # updates and avoid deadlocks with concurrent inserts for this asset.
        frappe.db.get_value("Asset", doc.asset, "name", for_update=True)
        latest = frappe.db.get_value(DOCTYPE, name, ["modified", "status"], as_dict=True, for_update=True)
        if not latest or latest.status != "Active" or str(latest.modified) != expected_modified:
            frappe.throw(_("This allocation has changed. Refresh the Planner and try again."))
        if cint(cancel):
            doc.status = "Cancelled"
        else:
            doc.update({field: values[field] for field in EDITABLE_FIELDS if field in values})
        doc.save()
    else:
        doc = frappe.new_doc(DOCTYPE)
        doc.asset = values.get("asset")
        doc.update({field: values[field] for field in EDITABLE_FIELDS if field in values})
        doc.insert()
    return doc.name
