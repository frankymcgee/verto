"""Credential readiness for a selected customer, site and mobilisation date."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import cint, getdate

from verto.api import qualifications
from verto.api.mobile.profile import require_login


REQUIREMENT = "Verto Mobilisation Requirement"
PROFILE_FIELDS = (
	"name", "employee_name", "company", "department", "designation", "employment_type",
	"branch", "status", "date_of_joining", "company_email", "cell_number", "reports_to",
)


def mobile_inductions():
	"""Expose only induction catalogue labels to signed-in employee self-service."""
	if not frappe.db.exists("DocType", REQUIREMENT):
		return {}
	return {
		row.credential: row
		for row in frappe.get_all(
			REQUIREMENT, filters={"kind": "Induction"},
			fields=["credential", "customer", "site", "enabled"], limit_page_length=0,
		)
	}


def credential_status(rows, rules, on_date, *, evidence_required=False, evidence_urls=()):
	"""Evaluate compliance from reviewed records, rather than stored daily status."""
	if not rules or not rules.is_qualification:
		return "Credential unavailable"
	current = next((row for row in rows if cint(row.get("is_current"))), None)
	if current and current.get("verification_status") == "Verified":
		if current.get("issue_date") and getdate(current.issue_date) > on_date:
			return "Not yet valid"
		if evidence_required and current.get("evidence") not in evidence_urls:
			return "Evidence missing"
		return qualifications.calculate_validity_status(
			is_current=True, has_expiry=rules.has_expiry, expiry_date=current.get("expiry_date"),
			does_not_expire=bool(cint(current.get("does_not_expire"))),
			warning_days=rules.expiry_warning_days, reference_date=on_date,
		) or "Expiry missing"
	if any(row.get("verification_status") == "Pending Verification" for row in rows):
		return "Pending Verification"
	return "Rejected" if current and current.get("verification_status") == "Rejected" else "Missing"


@frappe.whitelist(methods=["GET"])
def get_employee_profile(employee, customer=None, site=None, mobilisation_date=None):
	require_login()
	frappe.local.response_headers["Cache-Control"] = "no-store"
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("read")
	doc.apply_fieldlevel_read_permissions()
	rows = doc.get(qualifications.QUALIFICATIONS_FIELD)
	credentials_visible = rows is not None
	rows = rows or []
	rules = qualifications._get_rules(row.get("qualification") for row in rows)
	profile = {field: doc.get(field) for field in PROFILE_FIELDS}
	records = [
		{
			"name": row.name,
			"credential": row.get("qualification"),
			"category": row.get("qualification_category"),
			"verification": row.get("verification_status"),
			"validity": credential_status([row], rules.get(row.get("qualification")), getdate())
			if cint(row.get("is_current")) else "Historical",
			"expiry_date": row.get("expiry_date"),
		}
		for row in rows if row.get("qualification")
	]
	result = {"profile": profile, "records": records, "readiness": None}
	if not customer:
		return result

	if not credentials_visible:
		frappe.throw(_("You do not have permission to check mobilisation requirements."), frappe.PermissionError)
	requirements = get_requirements(customer, site)
	rules.update(qualifications._get_rules(item.credential for item in requirements if item.credential not in rules))
	result["readiness"] = evaluate_readiness(doc, rows, requirements, rules, getdate(mobilisation_date), site)
	return result


def get_requirements(customer, site):
	frappe.get_doc("Customer", customer).check_permission("read")
	if site:
		frappe.get_doc("Shift Location", site).check_permission("read")
	# Configuration is all-or-nothing for readiness. A filtered result cannot
	# establish compliance because it may omit applicable requirements.
	if not frappe.has_permission(REQUIREMENT, "read"):
		frappe.throw(_("You do not have permission to check mobilisation requirements."), frappe.PermissionError)
	filters = {"customer": customer, "enabled": 1}
	requirements = frappe.get_list(
		REQUIREMENT, filters=filters, fields=["name", "kind", "credential", "site"], limit_page_length=0,
	)
	if len(requirements) != frappe.db.count(REQUIREMENT, filters):
		frappe.throw(_("You do not have access to all requirements for this customer."), frappe.PermissionError)
	return [item for item in requirements if not item.site or item.site == site]


def evaluate_readiness(doc, rows, requirements, rules, on_date, site, *, start_date=None):
	groups = defaultdict(list)
	for row in rows:
		groups[row.get("qualification")].append(row)
	evidence_urls = {
		row.get("evidence") for item in requirements if item.kind == "Induction"
		for row in groups[item.credential]
		if cint(row.get("is_current")) and row.get("evidence") and row.evidence.startswith("/private/files/")
		and frappe.db.exists("File", {
			"is_private": 1, "file_url": row.evidence, "attached_to_doctype": "Employee",
			"attached_to_name": doc.name, "is_folder": 0,
		})
	}
	requirements = [frappe._dict(item) for item in requirements]
	for item in requirements:
		rule = rules.get(item.credential)
		item.status = credential_status(
			groups[item.credential], rule, on_date,
			evidence_required=item.kind == "Induction",
			evidence_urls=evidence_urls,
		)
		if start_date and start_date != on_date and item.status in ("Valid", "Expiring Soon"):
			start_status = credential_status(groups[item.credential], rule, start_date)
			if start_status == "Not yet valid":
				item.status = start_status
		item.expiry_date = next(
			(row.get("expiry_date") for row in groups[item.credential] if cint(row.get("is_current"))), None
		)
	profile_active = doc.get("status") == "Active"
	return {
		"date": on_date,
		"requirements": requirements,
		"status": (
			"Employee inactive" if not profile_active else
			"Action required" if any(item.status not in ("Valid", "Expiring Soon") for item in requirements) else
			"No requirements configured" if not requirements else
			"Customer requirements met · Select a site" if not site else
			"Customer requirements met · No site requirements configured" if not any(item.site for item in requirements) else
			"Ready"
		),
	}


def assignment_status(readiness, site):
	statuses = {item.status for item in readiness["requirements"]}
	if readiness["status"] == "Employee inactive" or statuses - {"Valid", "Expiring Soon", "Pending Verification"}:
		return "Requirements unmet"
	if statuses & {"Expiring Soon", "Pending Verification"}:
		return "Action pending"
	return "Ready" if site and statuses else "Not assessed"


@frappe.whitelist(methods=["POST"])
def get_assignment_readiness(employees, project, site, start_date, end_date):
	"""Check the selected scheduling scope without returning employee profile data."""
	require_login()
	frappe.local.response_headers["Cache-Control"] = "no-store"
	if not isinstance(employees, list) or len(employees) > 50 or any(
		not isinstance(employee, str) or not employee for employee in employees
	):
		frappe.throw(_("Select up to 50 employees per readiness check."))
	if not start_date or not end_date or getdate(start_date) > getdate(end_date):
		frappe.throw(_("Select a valid assignment date range."))
	start, end = getdate(start_date), getdate(end_date)
	project_doc = frappe.get_doc("Project", project)
	project_doc.check_permission("read")
	project_doc.apply_fieldlevel_read_permissions()
	customer = project_doc.get("customer")
	if not customer or not employees:
		return {}
	requirements = get_requirements(customer, site)
	rules = qualifications._get_rules(item.credential for item in requirements)
	readable = frappe.get_list("Employee", filters={"name": ["in", employees]}, pluck="name", limit_page_length=0)
	result = {}
	for employee in readable:
		doc = frappe.get_doc("Employee", employee)
		if not doc.has_permission("read"):
			continue
		doc.apply_fieldlevel_read_permissions()
		rows = doc.get(qualifications.QUALIFICATIONS_FIELD)
		if rows is None:
			continue
		readiness = evaluate_readiness(doc, rows, requirements, rules, end, site, start_date=start)
		readiness["inactive"] = readiness["status"] == "Employee inactive"
		readiness["status"] = assignment_status(readiness, site)
		result[employee] = readiness
	return result
