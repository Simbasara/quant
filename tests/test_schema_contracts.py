import unittest

from quant_research.schemas import Severity, ValidationIssue, ValidationResult
from quant_research.schemas.common import parse_iso_date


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

    def test_parse_iso_date_reports_non_string_values_as_blockers(self):
        issues = []

        parsed = parse_iso_date("start_date", 123, issues)

        self.assertIsNone(parsed)
        self.assertEqual(
            [issue.to_dict() for issue in issues],
            [
                {
                    "field": "start_date",
                    "severity": "blocker",
                    "message": "start_date must be an ISO date",
                }
            ],
        )


if __name__ == "__main__":
    unittest.main()
