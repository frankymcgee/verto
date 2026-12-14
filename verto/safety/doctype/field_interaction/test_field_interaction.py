from frappe import new_doc
from frappe.tests import IntegrationTestCase


class TestFieldInteraction(IntegrationTestCase):
    def test_mobile_observation_score_excludes_na(self):
        doc = new_doc("Field Interaction")
        doc.quality_precommencement = "Yes"
        doc.tools_used_safely = "Yes (fixed on the spot)"
        doc.personnel_wearing_correct_ppe = "No"
        doc.personnel_briefed_on_job_hazards = "N/A"

        result = doc.mobile_field_change("personnel_briefed_on_job_hazards")["values"]
        self.assertEqual(result["compliance_answer_count"], 3)
        self.assertEqual(result["compliance_percentage"], 58.33)

    def test_no_applicable_answers_is_unscored(self):
        doc = new_doc("Field Interaction")
        doc.quality_precommencement = "N/A"
        doc.set_compliance_percentage()
        self.assertEqual(doc.compliance_answer_count, 0)
        self.assertIsNone(doc.compliance_percentage)
        self.assertEqual(doc.observed_score_label, "Not scored")
