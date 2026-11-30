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

	frappe.get_doc("Customer", customer).check_permission("read")
	if site:
		frappe.get_doc("Shift Location", site).check_permission("read")
	# Configuration is all-or-nothing for readiness. A filtered result cannot
	# establish compliance because it may omit applicable requirements.
	if not credentials_visible or not frappe.has_permission(REQUIREMENT, "read"):
		frappe.throw(_("You do not have permission to check mobilisation requirements."), frappe.PermissionError)
	on_date = getdate(mobilisation_date)
	filters = {"customer": customer, "enabled": 1}
	requirements = frappe.get_list(
		REQUIREMENT, filters=filters, fields=["name", "kind", "credential", "site"], limit_page_length=0,
	)
	if len(requirements) != frappe.db.count(REQUIREMENT, filters):
		frappe.throw(_("You do not have access to all requirements for this customer."), frappe.PermissionError)
	requirements = [item for item in requirements if not item.site or item.site == site]
	groups = defaultdict(list)
	for row in rows:
		groups[row.get("qualification")].append(row)
	rules.update(qualifications._get_rules(item.credential for item in requirements if item.credential not in rules))
	evidence_urls = {
		row.get("evidence") for row in rows
		if row.get("evidence") and row.evidence.startswith("/private/files/")
		and frappe.db.exists("File", {
			"is_private": 1, "file_url": row.evidence, "attached_to_doctype": "Employee",
			"attached_to_name": doc.name, "is_folder": 0,
		})
	}
	for item in requirements:
		rule = rules.get(item.credential)
		item.status = credential_status(
			groups[item.credential], rule, on_date,
			evidence_required=item.kind == "Induction" or bool(rule and rule.requires_evidence),
			evidence_urls=evidence_urls,
		)
		item.expiry_date = next(
			(row.get("expiry_date") for row in groups[item.credential] if cint(row.get("is_current"))), None
		)
	profile_active = profile["status"] == "Active"
	result["readiness"] = {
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
	return result
