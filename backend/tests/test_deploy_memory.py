import unittest
from pydantic import ValidationError
from app.api.models import DeployRequest


class DeployMemoryBudgetTests(unittest.TestCase):
    def test_optional_budget_preserves_existing_configuration(self):
        self.assertIsNone(DeployRequest().gpu_memory_utilization)

    def test_accepts_explicit_memory_budget(self):
        self.assertEqual(DeployRequest(gpu_memory_utilization=0.35).gpu_memory_utilization, 0.35)

    def test_rejects_invalid_memory_budgets(self):
        for value in (0, -0.1, 1.01, float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                DeployRequest(gpu_memory_utilization=value)
