from frappe.model.document import Document

from verto.api.planner_assets import validate_allocation
from verto.api.planner_realtime import publish_scope


class VertoAssetAllocation(Document):
    def validate(self):
        validate_allocation(self)

    def on_update(self):
        publish_scope("roster")
