from frappe import new_doc
from frappe.tests import IntegrationTestCase


class TestCriticalControlVerification(IntegrationTestCase):
    def test_save_validation_scores_fixed_answer_and_ignores_na(self):
        doc = new_doc("Critical Control Verification")
        doc.ccv_selected = "Confined Space"
        doc.cs_qual = "Yes (Fixed on the spot)"
        doc.cs_sentry = "No"
        doc.cs_energy_source = "N/A"
        doc.lo_qual = "Yes"  # Stale answer from a different risk tab.
        doc.validate()
        self.assertEqual(doc.compliance_answer_count, 2)
        self.assertEqual(doc.compliance_percentage, 37.5)

    def test_recorded_no_is_not_unscored(self):
        doc = new_doc("Critical Control Verification")
        doc.ccv_selected = "Confined Space"
        doc.cs_sentry = "No"
        doc.validate()
        self.assertEqual(doc.compliance_answer_count, 1)
        self.assertEqual(doc.compliance_percentage, 0)
        self.assertEqual(doc.observed_score_label, "0%")

    def test_hot_works_questions_do_not_need_legacy_dependency(self):
        doc = new_doc("Critical Control Verification")
        doc.ccv_selected = "Hot Works"
        doc.hw_ppe = "Yes"
        doc.cs_qual = "No"
        doc.validate()
        self.assertEqual(doc.compliance_answer_count, 1)
        self.assertEqual(doc.observed_score_label, "100%")
