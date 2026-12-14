# Copyright (c) 2024, Webwire and contributors
# For license information, please see license.txt

from frappe.model.document import Document

from verto.safety.observation_scoring import set_observation_score


class CriticalControlVerification(Document):
    def validate(self):
        set_observation_score(
            self,
            (
                df.fieldname
                for df in self.meta.fields
                if df.fieldtype == "Select"
                and {"yes", "no", "n/a"} <= set((df.options or "").casefold().splitlines())
            ),
        )
