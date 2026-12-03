"""Day-based asset allocations for the annual Planner."""

import frappe
from frappe import _
from frappe.utils import cint, getdate

from verto.api.planner_realtime import can_subscribe

DOCTYPE = "Verto Asset Allocation"
UNAVAILABLE_STATUSES = ("Sold", "Scrapped", "Cancelled", "Work In Progress", "In Maintenance", "Out of Order")
EDITABLE_FIELDS = ("allocation_type", "project", "task", "site", "start_date", "end_date", "notes")


def allocation_resource(doc):
    asset = getattr(doc, "asset", None)
    vehicle = getattr(doc, "vehicle", None)
    if bool(asset) == bool(vehicle):
        frappe.throw(_("Select exactly one Asset or Vehicle."))
    return ("Asset", "asset", asset) if asset else ("Vehicle", "vehicle", vehicle)


def sole_company():
    # Legacy Vehicles may have no Company. Their ownership is only unambiguous
    # when the entire site has one company.
    if frappe.db.count("Company") == 1:
        return frappe.db.get_value("Company", {}, "name")
    return None


def validate_allocation(doc):
    doctype, link_field, resource = allocation_resource(doc)
    previous = doc.get_doc_before_save()
    if previous and allocation_resource(previous) != (doctype, link_field, resource):
        frappe.throw(_("The resource on an allocation cannot be changed."))
    if not doc.start_date or not doc.end_date or getdate(doc.end_date) < getdate(doc.start_date):
        frappe.throw(_("Enter an end date on or after the start date."))
    frappe.get_doc(doctype, resource).check_permission("read")
    # Serialize all writes for a unit. The overlap query is also a locking read
    # so it sees commits made while this transaction waited for the asset row.
    fields = ["company", "status", "docstatus"] if doctype == "Asset" else ["company"]
    resource_state = frappe.db.get_value(doctype, resource, fields, as_dict=True, for_update=True)
    doc.company = resource_state.company
    if doctype == "Vehicle" and not doc.company:
        doc.company = sole_company()
        if doc.company:
            frappe.get_doc("Company", doc.company).check_permission("read")
    if not doc.company:
        frappe.throw(_("Set a company on the resource before making an allocation."))
    if doc.status == "Cancelled":
        return
    if doc.allocation_type == "Booking":
        if doctype == "Asset" and (resource_state.docstatus != 1 or resource_state.status in UNAVAILABLE_STATUSES):
            frappe.throw(_("This asset is not available to book."))
        if doc.project:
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
            doc.task = None
    else:
        doc.project = None
        doc.task = None
    if doc.site:
        frappe.get_doc("Shift Location", doc.site).check_permission("read")

    overlap = frappe.db.get_value(DOCTYPE, {
        link_field: resource,
        "name": ["!=", doc.name or ""],
        "status": "Active",
        "start_date": ["<=", doc.end_date],
        "end_date": [">=", doc.start_date],
    }, "name", for_update=True)
    if overlap:
        frappe.throw(_("This resource already has an allocation or availability block during those dates."))


@frappe.whitelist(methods=["GET"])
def get_year(company, start_date, end_date):
    if not can_subscribe() or not frappe.has_permission(DOCTYPE, "read"):
        frappe.throw(_("You do not have permission to view asset allocations."), frappe.PermissionError)
    frappe.get_doc("Company", company).check_permission("read")
    start, end = getdate(start_date), getdate(end_date)
    if end < start or (end - start).days > 365:
        frappe.throw(_("Select a date range of up to one year."))

    assets = frappe.get_list("Asset", filters={"company": company, "docstatus": 1},
                            fields=["name", "asset_name", "asset_category", "status"],
                            order_by="asset_name asc, name asc", limit_page_length=0) if frappe.has_permission("Asset", "read") else []
    vehicle_access = frappe.has_permission("Vehicle", "read")
    vehicles = []
    if vehicle_access:
        company_filters = [["company", "=", company]]
        if sole_company() == company:
            company_filters.append(["company", "is", "not set"])
        vehicles = frappe.get_list(
            "Vehicle", or_filters=company_filters, fields=["name", "license_plate", "make", "model"],
            order_by="license_plate asc", limit_page_length=0,
        )
    filters = {"company": company, "status": "Active", "start_date": ["<=", end], "end_date": [">=", start]}
    fields = ["name", "asset", "vehicle", "allocation_type", "project", "task", "site",
              "start_date", "end_date", "notes", "modified"]
    allocations = []
    for link_field, resources in (("asset", assets), ("vehicle", vehicles)):
        if resources:
            allocations.extend(frappe.get_list(
                DOCTYPE, filters={**filters, link_field: ["in", [row.name for row in resources]]},
                fields=fields, limit_page_length=0,
            ))
    project_ids = {row.project for row in allocations if row.project}
    if project_ids and frappe.has_permission("Project", "read"):
        projects = frappe.get_list("Project", filters={"name": ["in", sorted(project_ids)]},
                                   fields=["name", "project_name"], limit_page_length=0)
        project_names = {row.name: row.project_name for row in projects}
        for row in allocations:
            row.project_name = project_names.get(row.project)
    allocated = {row.asset for row in allocations}
    return {
        "assets": [asset for asset in assets if asset.name in allocated or asset.status not in ("Sold", "Scrapped")],
        "vehicles": vehicles,
        "vehicle_access": bool(vehicle_access),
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
        doctype, _link_field, resource = allocation_resource(doc)
        frappe.db.get_value(doctype, resource, "name", for_update=True)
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
        doc.vehicle = values.get("vehicle")
        doc.update({field: values[field] for field in EDITABLE_FIELDS if field in values})
        doc.insert()
    return doc.name
