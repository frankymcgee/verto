# Copyright (c) 2024, Webwire and contributors
# For license information, please see license.txt

import re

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
                and self.answer_is_for_selected_ccv(df)
            ),
        )

    def answer_is_for_selected_ccv(self, df):
        # Most risk tabs carry the selection in their question metadata.
        # The newer Hot Works questions do not and use a dedicated prefix.
        if df.fieldname.startswith("hw_"):
            return self.ccv_selected == "Hot Works"
        condition = re.fullmatch(r'eval:doc\.ccv_selected\s*==\s*"([^"]+)"', df.mandatory_depends_on or "")
        return bool(condition and condition[1] == self.ccv_selected)
