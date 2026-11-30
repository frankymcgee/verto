import frappe
from frappe import _
from frappe.model.document import Document


class VertoMobilisationRequirement(Document):
	def validate(self):
		skill = frappe.db.get_value(
			"Skill", self.credential, ["is_qualification", "requires_evidence"], as_dict=True
		)
		if not skill or not skill.is_qualification:
			frappe.throw(_("Choose a Skill enabled as a qualification."))
		if self.kind == "Induction" and not skill.requires_evidence:
			frappe.throw(_("Enable Requires Evidence on the induction Skill."))
		previous = self.get_doc_before_save()
		if previous and any(previous.get(field) != self.get(field) for field in ("customer", "site", "credential", "kind")):
			frappe.throw(_("Disable this requirement and create a new one to change its scope or credential."))
		if self.kind == "Induction" and frappe.db.exists(
			self.doctype, {"credential": self.credential, "kind": "Induction", "name": ["!=", self.name]}
		):
			frappe.throw(_("Use a separate Skill for each customer or site induction. Re-enable the existing requirement if needed."))
