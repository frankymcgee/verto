"""Shift Type availability for Planner assignments."""

ACTIVE_FIELD = "custom_planner_active"


def ensure_shift_type_active_field():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields({
        "Shift Type": [{
            "fieldname": ACTIVE_FIELD,
            "fieldtype": "Check",
            "label": "Active in Planner",
            "insert_after": "start_time",
            "default": "1",
            "description": "Offer this shift type when assigning shifts in the Planner.",
        }],
    }, update=False)
    return True
