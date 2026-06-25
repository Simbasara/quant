import unittest

from quant_research.schemas import Severity, ValidationIssue, ValidationResult


class SchemaContractTests(unittest.TestCase):
    def test_validation_result_reports_blockers(self):
        result = ValidationResult(
            issues=[
                ValidationIssue(
                    field="research_id",
                    severity=Severity.BLOCKER,
                    message="research_id is required",
                )
            ]
        )

        self.assertFalse(result.passed)
        self.assertTrue(result.has_blockers)
        self.assertEqual(
            result.to_dict(),
            {
                "passed": False,
                "has_blockers": True,
                "issues": [
                    {
                        "field": "research_id",
                        "severity": "blocker",
                        "message": "research_id is required",
                    }
                ],
            },
        )

    def test_validation_result_passes_without_issues(self):
        result = ValidationResult()

        self.assertTrue(result.passed)
        self.assertFalse(result.has_blockers)
        self.assertEqual(result.to_dict(), {"passed": True, "has_blockers": False, "issues": []})


if __name__ == "__main__":
    unittest.main()
