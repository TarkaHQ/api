#!/usr/bin/env python3
"""Regression tests for the Agent Host Compose trust boundary."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("validate_agent_host_templates.py")
SPEC = importlib.util.spec_from_file_location("agent_host_validator", SCRIPT)
assert SPEC and SPEC.loader
VALIDATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VALIDATOR)


METADATA = """  id: test
  variables:
    - name: APP_PASSWORD
      secret: true
"""
OPENCLAW_ROUTE_METADATA = """  routes:
    - service: openclaw
      port: 8080
      path: /
  variables:
    - name: APP_PASSWORD
"""
SAFE = """x-tarka:
  id: test
services:
  app:
    image: example.invalid/app@sha256:{digest}
    environment:
      APP_PASSWORD: ${{APP_PASSWORD}}
    expose: ["8080"]
    volumes:
      - app-data:/data
volumes:
  app-data:
""".format(digest="0" * 64)


class AgentHostTemplateSecurityTests(unittest.TestCase):
    def test_auto_ontology_only_publishes_the_authenticated_frontend(self) -> None:
        source = VALIDATOR.CONTRACTS / "auto-ontology.compose.yaml"
        document = source.read_text()
        metadata, services = document.split("\nservices:", 1)
        VALIDATOR.validate_public_route("auto-ontology", metadata, source)
        for service in ("mcp", "postgres", "auto-ontology", "ingestion-service"):
            with self.subTest(service=service), self.assertRaises(ValueError):
                VALIDATOR.validate_public_route(
                    "auto-ontology", metadata.replace("service: frontend", f"service: {service}"), source
                )
        self.assertIn('default: "false"', metadata.split("name: TARKA_SAMPLE_DATA")[1])
        self.assertIn("secret: true", metadata.split("name: AUTO_ONTOLOGY_ADMIN_PASSWORD")[1].split("- name:")[0])
        self.assertEqual(services.count("expose:"), 1)
        self.assertIn('expose: ["3003"]', services.split("\n  mcp:")[1])
        self.assertEqual(services.count("${AUTO_ONTOLOGY_ADMIN_PASSWORD}"), 1)
        self.assertNotIn("NVIDIA_API_KEY", services)

    def test_n8n_bootstrap_boundary(self) -> None:
        source = VALIDATOR.CONTRACTS / "n8n.compose.yaml"
        document = source.read_text()
        metadata = document.split("\nservices:", 1)[0]
        VALIDATOR.validate_n8n_authentication_boundary(document, metadata, source)
        for before, after in (
            ("N8N_LISTEN_ADDRESS: '127.0.0.1'", "N8N_LISTEN_ADDRESS: '0.0.0.0'"),
            ("showSetupOnFirstLoad !== false", "false"),
            ("unset N8N_OWNER_EMAIL N8N_OWNER_PASSWORD", "true"),
            ("http://127.0.0.1:5678/healthz/readiness", "http://127.0.0.1:5677/healthz/readiness"),
            ("url: 'http://tarka/v1'", "url: 'https://api.openai.com/v1'"),
        ):
            with self.subTest(before=before), self.assertRaises(ValueError):
                VALIDATOR.validate_n8n_authentication_boundary(document.replace(before, after), metadata, source)

    def test_onyx_search_service_matches_current_backend(self) -> None:
        document = (VALIDATOR.CONTRACTS / "onyx.compose.yaml").read_text()
        self.assertEqual(document.count("OPENSEARCH_HOST: index"), 2)
        self.assertEqual(document.count('OPENSEARCH_USE_SSL: "false"'), 2)
        self.assertIn("image: opensearchproject/opensearch:3.6.0@sha256:", document)
        self.assertIn("opensearch-data:/usr/share/opensearch/data", document)
        self.assertIn('node.store.allow_mmap: "false"', document)
        self.assertNotIn("vespa-volume", document)
        self.assertLess(document.index("/_cluster/health?wait_for_status=yellow"), document.index("alembic upgrade head"))
        self.assertIn('not health.get("timed_out")', document)
        metadata = document.split("\nservices:", 1)[0]
        self.assertNotIn("service: index", metadata)
        self.assertIn("service: api-server\n      port: 8080\n      path: /api", metadata)
        self.assertIn("API_PREFIX: /api", document)
        VALIDATOR.validate_public_route("onyx", metadata, Path("onyx.yaml"))
        for old, new in (("service: api-server", "service: index"), ("port: 8080", "port: 8081"), ("path: /api", "path: /")):
            with self.subTest(route=old), self.assertRaises(ValueError):
                VALIDATOR.validate_public_route("onyx", metadata.replace(old, new), Path("onyx.yaml"))
        VALIDATOR.validate_compose_security(document, metadata, Path("onyx.yaml"))

    def validate(self, document: str) -> None:
        VALIDATOR.validate_compose_security(document, METADATA, Path("test.yaml"))

    def test_safe_named_volume_and_declared_secret_are_allowed(self) -> None:
        self.validate(SAFE)

    def test_duplicate_runtime_policy_key_is_rejected(self) -> None:
        document = SAFE.replace(
            "  id: test\n",
            "  id: test\n"
            "  runtime_profile:\n"
            "    managed_model: true\n"
            "    managed_model: false\n",
        )

        with self.assertRaisesRegex(ValueError, "duplicate mapping key 'managed_model'"):
            self.validate(document)

    def test_duplicate_service_name_is_rejected(self) -> None:
        document = """services:
  app:
    image: example.invalid/one@sha256:{digest}
  app:
    image: example.invalid/two@sha256:{digest}
""".format(digest="0" * 64)

        with self.assertRaisesRegex(ValueError, "duplicate mapping key 'app'"):
            VALIDATOR.validate_unique_block_mapping_keys(document, Path("test.yaml"))

    def test_same_keys_in_distinct_services_and_sequence_items_are_allowed(self) -> None:
        document = """x-tarka:
  variables:
    - name: FIRST_TOKEN
      secret: true
    - name: SECOND_TOKEN
      secret: true
services:
  first:
    image: example.invalid/one@sha256:{digest}
  second:
    image: example.invalid/two@sha256:{digest}
""".format(digest="0" * 64)

        VALIDATOR.validate_unique_block_mapping_keys(document, Path("test.yaml"))

    def test_block_scalar_contents_are_not_parsed_as_yaml_keys(self) -> None:
        document = """services:
  app:
    command: |
      privileged: true
      privileged: false
    image: example.invalid/app@sha256:{digest}
""".format(digest="0" * 64)

        VALIDATOR.validate_unique_block_mapping_keys(document, Path("test.yaml"))

    def test_sequence_mapping_block_scalar_ends_at_sibling_key(self) -> None:
        document = """items:
  - script: |
      duplicate: ignored
      duplicate: ignored
    policy: true
    policy: false
"""

        with self.assertRaisesRegex(ValueError, "duplicate mapping key 'policy'"):
            VALIDATOR.validate_unique_block_mapping_keys(document, Path("test.yaml"))

    def test_sensitive_variable_must_be_marked_secret(self) -> None:
        metadata = METADATA.replace("      secret: true\n", "")

        with self.assertRaisesRegex(ValueError, "must declare secret: true"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_duplicate_variable_declaration_is_rejected(self) -> None:
        metadata = METADATA + "    - name: APP_PASSWORD\n      secret: true\n"

        with self.assertRaisesRegex(ValueError, "duplicate variable declaration"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_duplicate_routes_metadata_is_rejected(self) -> None:
        metadata = (
            OPENCLAW_ROUTE_METADATA.replace(
                "  variables:",
                "  routes:\n    - service: browser\n      port: 9223\n      path: /\n  variables:",
            )
        )

        with self.assertRaisesRegex(ValueError, "duplicate x-tarka keys"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("openclaw.compose.yaml")
            )

    def test_quoted_metadata_key_is_rejected(self) -> None:
        metadata = METADATA.replace("  variables:", '  "variables":')

        with self.assertRaisesRegex(ValueError, "quoted x-tarka keys"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_escaped_quoted_metadata_key_is_rejected(self) -> None:
        metadata = METADATA.replace("  variables:", '  "vari\\u0061bles":')

        with self.assertRaisesRegex(ValueError, "quoted x-tarka keys"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_whitespace_before_metadata_key_colon_is_rejected(self) -> None:
        metadata = METADATA.replace("  variables:", "  variables :")

        with self.assertRaisesRegex(ValueError, "whitespace before"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_nested_secret_flag_cannot_mark_variable_secret(self) -> None:
        metadata = METADATA.replace(
            "      secret: true",
            "      metadata:\n        secret: true",
        )

        with self.assertRaisesRegex(ValueError, "must declare secret: true"):
            VALIDATOR.validate_compose_security(
                SAFE, metadata, Path("test.yaml")
            )

    def test_host_bind_mount_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "host bind mounts"):
            self.validate(SAFE.replace("app-data:/data", "/etc:/host"))

    def test_long_form_volume_is_rejected(self) -> None:
        document = SAFE.replace(
            "      - app-data:/data", "      - type: bind\n        source: /etc\n        target: /host"
        )
        with self.assertRaisesRegex(ValueError, "long-form volumes"):
            self.validate(document)

    def test_host_port_publish_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "service key 'ports' is forbidden"):
            self.validate(SAFE.replace('    expose: ["8080"]', '    ports: ["8080:8080"]'))

    def test_privileged_service_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "service key 'privileged' is forbidden"):
            self.validate(SAFE.replace("    environment:", "    privileged: true\n    environment:"))

    def test_platform_managed_container_overrides_are_rejected(self) -> None:
        for key, value in (
            ("container_name", "platform-control"),
            ("gpus", "all"),
            ("isolation", "default"),
            ("use_api_socket", "true"),
        ):
            with self.subTest(key=key):
                document = SAFE.replace(
                    "    environment:",
                    f"    {key}: {value}\n    environment:",
                )
                with self.assertRaisesRegex(
                    ValueError,
                    rf"service key '{key}' is forbidden",
                ):
                    self.validate(document)

    def test_whitespace_before_forbidden_key_colon_is_rejected(self) -> None:
        document = SAFE.replace(
            "    environment:", "    privileged : true\n    environment:"
        )
        with self.assertRaisesRegex(ValueError, "service key 'privileged' is forbidden"):
            self.validate(document)

    def test_undeclared_interpolation_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "undeclared Compose variables"):
            self.validate(SAFE.replace("${APP_PASSWORD}", "${UNDECLARED_TOKEN}"))

    def test_literal_secret_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "sensitive environment variable"):
            self.validate(SAFE.replace("${APP_PASSWORD}", "hard-coded"))

    def test_lowercase_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "APP_PASSWORD: ${APP_PASSWORD}",
            "password: hard-coded",
        )
        with self.assertRaisesRegex(ValueError, "sensitive environment variable"):
            self.validate(document)

    def test_hyphenated_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "APP_PASSWORD: ${APP_PASSWORD}",
            "PASSWORD-DATA: hard-coded",
        )
        with self.assertRaisesRegex(ValueError, "sensitive environment variable"):
            self.validate(document)

    def test_dotted_api_key_literal_is_rejected(self) -> None:
        document = SAFE.replace(
            "APP_PASSWORD: ${APP_PASSWORD}",
            "api.key: hard-coded",
        )
        with self.assertRaisesRegex(ValueError, "sensitive environment variable"):
            self.validate(document)

    def test_lowercase_environment_name_can_use_declared_secret(self) -> None:
        self.validate(
            SAFE.replace(
                "APP_PASSWORD: ${APP_PASSWORD}",
                "password: ${APP_PASSWORD}",
            )
        )

    def test_list_style_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "      APP_PASSWORD: ${APP_PASSWORD}",
            '      - "APP_PASSWORD=hard-coded"',
        )
        with self.assertRaisesRegex(ValueError, "must use mapping syntax"):
            self.validate(document)

    def test_lowercase_list_style_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "      APP_PASSWORD: ${APP_PASSWORD}",
            '      - "password=hard-coded"',
        )
        with self.assertRaisesRegex(ValueError, "must use mapping syntax"):
            self.validate(document)

    def test_hyphenated_list_style_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "      APP_PASSWORD: ${APP_PASSWORD}",
            '      - "api-key=hard-coded"',
        )
        with self.assertRaisesRegex(ValueError, "must use mapping syntax"):
            self.validate(document)

    def test_sensitive_word_in_named_volume_is_not_an_environment_value(self) -> None:
        self.validate(SAFE.replace("app-data", "password-data"))

    def test_flow_style_literal_secret_is_rejected(self) -> None:
        document = SAFE.replace(
            "    environment:\n      APP_PASSWORD: ${APP_PASSWORD}",
            "    environment: {APP_PASSWORD: hard-coded}",
        )
        with self.assertRaisesRegex(ValueError, "block mapping syntax"):
            self.validate(document)

    def test_flow_style_service_is_rejected_before_image_validation(self) -> None:
        document = """x-tarka:
  id: test
services:
  app: {image: example.invalid/app:latest, privileged: true, expose: ["8080"]}
"""

        with self.assertRaisesRegex(ValueError, "canonical block mapping syntax"):
            self.validate(document)

    def test_explicit_yaml_key_is_rejected(self) -> None:
        document = SAFE.replace(
            "    environment:", "    ? privileged\n    : true\n    environment:"
        )
        with self.assertRaisesRegex(ValueError, "explicit YAML keys"):
            self.validate(document)

    def test_environment_alias_is_rejected(self) -> None:
        document = SAFE.replace(
            "  id: test",
            "  id: test\n  hidden_environment: &hidden_environment\n    APP_PASSWORD: hard-coded",
        ).replace(
            "    environment:\n      APP_PASSWORD: ${APP_PASSWORD}",
            "    environment: *hidden_environment",
        )
        with self.assertRaisesRegex(ValueError, "tags, anchors, and aliases"):
            self.validate(document)

    def test_tag_anchor_or_alias_cannot_hide_forbidden_key(self) -> None:
        for syntax in (
            "!!str privileged: true",
            "&danger privileged: true",
            "*danger: true",
        ):
            with self.subTest(syntax=syntax):
                document = SAFE.replace(
                    "    environment:",
                    f"    {syntax}\n    environment:",
                )
                with self.assertRaisesRegex(
                    ValueError,
                    "tags, anchors, and aliases",
                ):
                    self.validate(document)

    def test_unknown_top_level_section_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "forbidden top-level keys"):
            self.validate(SAFE + "networks:\n  host-access:\n")

    def test_external_named_volume_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "empty, internal declarations"):
            self.validate(SAFE.replace("  app-data:\n", "  app-data:\n    external: true\n"))

    def test_undeclared_named_volume_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "undeclared named volumes"):
            self.validate(SAFE.replace("app-data:/data", "missing:/data"))

    def test_yaml_merge_key_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "YAML merge keys"):
            self.validate(SAFE.replace("    image:", "    <<: *defaults\n    image:"))

    def test_quoted_forbidden_key_cannot_bypass_validation(self) -> None:
        document = SAFE.replace(
            "    environment:", '    "privileged": true\n    environment:'
        )
        with self.assertRaisesRegex(ValueError, "quoted Compose keys"):
            self.validate(document)

    def test_escaped_quoted_forbidden_key_cannot_bypass_validation(self) -> None:
        document = SAFE.replace(
            "    environment:",
            '    "privi\\u006ceged": true\n    environment:',
        )
        with self.assertRaisesRegex(ValueError, "quoted Compose keys"):
            self.validate(document)

    def test_reviewed_public_route_is_allowed(self) -> None:
        VALIDATOR.validate_public_route(
            "openclaw", OPENCLAW_ROUTE_METADATA, Path("openclaw.compose.yaml")
        )

    def test_internal_service_route_is_rejected(self) -> None:
        metadata = OPENCLAW_ROUTE_METADATA.replace(
            "service: openclaw", "service: browser"
        ).replace("port: 8080", "port: 9223")

        with self.assertRaisesRegex(ValueError, "reviewed template boundary"):
            VALIDATOR.validate_public_route(
                "openclaw", metadata, Path("openclaw.compose.yaml")
            )

    def test_unreviewed_template_route_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "explicitly reviewed public route"):
            VALIDATOR.validate_public_route(
                "new-template", OPENCLAW_ROUTE_METADATA, Path("new.compose.yaml")
            )


if __name__ == "__main__":
    unittest.main()
