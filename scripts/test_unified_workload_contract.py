"""Verify unified tarka.run workload, execution, and cached template contracts."""
from __future__ import annotations

import unittest
from pathlib import Path

from strict_json import load_json_object

ROOT = Path(__file__).resolve().parents[1]


class UnifiedWorkloadContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.document = load_json_object(ROOT / "openapi/tarka-control-v1.swagger.json")
        cls.paths = cls.document["paths"]
        cls.definitions = cls.document["definitions"]

    def test_unified_workload_crud_exec_runs_and_terminals_published(self) -> None:
        expected = {
            "/control/v1/orgs/{org_id}/compute/workloads": {"get", "post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}": {"get", "patch", "delete"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}:power": {"post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}:execute": {"post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/executions/{execution_id}": {"get"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/runs": {"get", "post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/runs/{run_id}": {"get"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/runs/{run_id}:cancel": {"post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/runs/{run_id}/logs": {"get"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/terminal-targets": {"get"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/terminals": {"post"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/terminals/{terminal_id}": {"get", "delete"},
            "/control/v1/orgs/{org_id}/compute/workloads/{workload_id}/terminals/{terminal_id}/write": {"post"},
            "/control/v1/orgs/{org_id}/templates": {"get", "post"},
            "/control/v1/orgs/{org_id}/templates/{template_id}": {"get", "patch", "delete"},
        }
        for route, methods in expected.items():
            with self.subTest(route=route):
                self.assertIn(route, self.paths)
                for method in methods:
                    self.assertIn(method, self.paths[route])
                    op = self.paths[route][method]
                    self.assertEqual(op.get("security", self.document["security"]), [{"bearerAuth": []}])

    def test_runtime_supports_30_day_runs_and_code_execution_flag(self) -> None:
        lifecycle = self.definitions["v1WorkloadLifecycle"]["properties"]
        self.assertEqual(lifecycle["max_lifetime_seconds"]["maximum"], 2592000)
        runtime = self.definitions["v1WorkloadRuntime"]["properties"]
        self.assertEqual(runtime["execution"]["$ref"], "#/definitions/v1WorkloadExecutionConfig")
        exec_cfg = self.definitions["v1WorkloadExecutionConfig"]["properties"]
        self.assertEqual(exec_cfg["enabled"]["type"], "boolean")
        self.assertEqual(exec_cfg["terminal_enabled"]["type"], "boolean")
        self.assertEqual(exec_cfg["untrusted_isolation"]["type"], "boolean")
        self.assertEqual(exec_cfg["max_exec_timeout_seconds"]["maximum"], 300)

    def test_template_source_supports_image_git_build_dependencies_and_compose(self) -> None:
        source = self.definitions["v1TemplateSource"]["properties"]
        for field in ("image", "build", "dependencies", "compose_yaml"):
            self.assertIn(field, source)
        tiers = self.definitions["v1TemplateCacheTier"]["enum"]
        self.assertIn("TEMPLATE_CACHE_TIER_NODE_CACHE", tiers)
        self.assertIn("TEMPLATE_CACHE_TIER_WARM_POOL", tiers)

    def test_unified_workload_source_supports_template_image_git_build_and_compose(self) -> None:
        source = self.definitions["v1WorkloadSource"]["properties"]
        for field in ("template", "image", "build", "compose_yaml"):
            self.assertIn(field, source)
        create = self.definitions["ProvisioningServiceCreateComputeWorkloadBody"]["properties"]
        self.assertEqual(create["unified"]["$ref"], "#/definitions/v1UnifiedWorkloadSpec")


if __name__ == "__main__":
    unittest.main()
