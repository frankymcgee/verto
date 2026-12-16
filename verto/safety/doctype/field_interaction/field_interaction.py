# Copyright (c) 2026, Webwire Pty Ltd and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

from verto.safety.observation_scoring import set_observation_score
from verto.safety.work_order_task import apply_work_order_task


COMPLIANCE_SKIP_FIELDNAME_PARTS = [
    "safety_category",
    "improvement_required",
    "peri_used",
]


class FieldInteraction(Document):
    def validate(self):
        self.set_work_order_number_from_task()
        self.set_task_from_work_order_number()
        self.set_compliance_percentage()

    def mobile_field_change(self, changed_fieldname=None):
        """
        Called by the Verto Mobile form renderer when a field changes.

        This does not save the document. It only applies the same business
        rules to the in-memory document and returns the changed values that
        the Vue form should merge back into its local form state.
        """
        updates = {}
        warnings = []

        if changed_fieldname in ("link_task", "scope_or_wo"):
            before = self.get("work_order_number")
            self.set_work_order_number_from_task()

            if self.get("work_order_number") != before:
                updates["work_order_number"] = self.get("work_order_number")

        if changed_fieldname in ("work_order_number", "scope_or_wo", "link_project"):
            task_updates, warning = self.set_task_from_work_order_number(strict=False)
            updates.update(task_updates)
            if warning:
                warnings.append(warning)

        if self.is_compliance_trigger_field(changed_fieldname):
            self.set_compliance_percentage()
            updates.update(
                compliance_percentage=self.get("compliance_percentage"),
                compliance_answer_count=self.get("compliance_answer_count"),
                observed_score_label=self.get("observed_score_label"),
            )

        return {
            "values": updates,
            "messages": [],
            "warnings": warnings,
        }

    def set_work_order_number_from_task(self):
        if self.get("scope_or_wo") != "Work Scope":
            return

        if not self.get("link_task"):
            return

        if not self.meta.has_field("work_order_number"):
            return

        work_order_number = frappe.db.get_value(
            "Task",
            self.get("link_task"),
            "work_order_number",
        )

        if work_order_number:
            self.set("work_order_number", work_order_number)

    def set_task_from_work_order_number(self, *, strict=True):
        return apply_work_order_task(self, strict=strict)

    def is_compliance_trigger_field(self, fieldname):
        if not fieldname:
            return True

        df = self.meta.get_field(fieldname)

        if not df:
            return False

        return self.is_compliance_select_field(df)

    def is_compliance_select_field(self, df):
        if df.fieldtype != "Select":
            return False

        fieldname = df.fieldname or ""

        for skip_part in COMPLIANCE_SKIP_FIELDNAME_PARTS:
            if skip_part in fieldname:
                return False

        return True

    def set_compliance_percentage(self):
        if not self.meta.has_field("compliance_percentage"):
            return

        set_observation_score(
            self,
            (df.fieldname for df in self.meta.fields if df.fieldname and self.is_compliance_select_field(df)),
        )
