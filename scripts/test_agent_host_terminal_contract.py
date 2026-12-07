from __future__ import annotations

import unittest

from validate_openapi import CONTROL_PATH, load


MAX_WRITE_BYTES = 16_384
MAX_OUTPUT_BYTES = 65_536
MAX_WAIT_SECONDS = 20
MAX_COLUMNS = 400
MAX_ROWS = 200
DEFAULT_COLUMNS = 100
DEFAULT_ROWS = 30

TERMINAL_BASE = "/control/v1/orgs/{org_id}/agent-hosts/{agent_host_id}/terminals"
TERMINAL_ITEM = TERMINAL_BASE + "/{terminal_id}"
TERMINAL_TARGETS = (
    "/control/v1/orgs/{org_id}/agent-hosts/{agent_host_id}/terminal-targets"
)


class AgentHostTerminalContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.document = load(CONTROL_PATH)
        self.definitions = self.document["definitions"]
        self.paths = self.document["paths"]

    def test_terminal_routes_keep_their_published_shapes(self) -> None:
        self.assertEqual(set(self.paths[TERMINAL_TARGETS]), {"get"})
        self.assertEqual(set(self.paths[TERMINAL_BASE]), {"post"})
        self.assertEqual(set(self.paths[TERMINAL_ITEM]), {"get", "delete"})
        self.assertEqual(
            set(self.paths[TERMINAL_ITEM + ":write"]),
            {"post"},
        )

    def test_closing_a_terminal_is_a_delete_on_the_session_only(self) -> None:
        delete = self.paths[TERMINAL_ITEM]["delete"]
        path_parameters = {
            parameter["name"]
            for parameter in delete.get("parameters", [])
            if parameter.get("in") == "path"
        }
        self.assertEqual(
            path_parameters,
            {"org_id", "agent_host_id", "terminal_id"},
        )
        self.assertNotIn(
            "agent_hosts/{agent_host_id}:delete",
            TERMINAL_ITEM,
        )

    def test_write_bounds_are_machine_readable(self) -> None:
        properties = self.definitions[
            "ProvisioningServiceWriteAgentHostTerminalBody"
        ]["properties"]
        self.assertEqual(properties["data"]["format"], "byte")
        self.assertEqual(properties["data"]["maxLength"], MAX_WRITE_BYTES)
        self.assertEqual(properties["cols"]["maximum"], MAX_COLUMNS)
        self.assertEqual(properties["rows"]["maximum"], MAX_ROWS)
        self.assertIn("16 KiB", properties["data"]["description"])

    def test_output_bounds_are_machine_readable(self) -> None:
        properties = self.definitions["v1AgentHostTerminalOutput"]["properties"]
        self.assertEqual(properties["data"]["format"], "byte")
        self.assertEqual(properties["data"]["maxLength"], MAX_OUTPUT_BYTES)
        self.assertIn("64 MiB", properties["data"]["description"])
        self.assertIn("output_lost", properties)
        self.assertIn("next_offset", properties)

    def test_create_session_bounds_are_machine_readable(self) -> None:
        properties = self.definitions[
            "ProvisioningServiceCreateAgentHostTerminalBody"
        ]["properties"]
        self.assertEqual(properties["cols"]["maximum"], MAX_COLUMNS)
        self.assertEqual(properties["rows"]["maximum"], MAX_ROWS)
        for field, low, high, default in (
            ("cols", 20, MAX_COLUMNS, DEFAULT_COLUMNS),
            ("rows", 5, MAX_ROWS, DEFAULT_ROWS),
        ):
            description = properties[field]["description"]
            self.assertIn(f"{low}..{high}", description)
            self.assertIn(str(default), description)

    def test_read_wait_is_bounded_and_documented(self) -> None:
        parameters = {
            parameter["name"]: parameter
            for parameter in self.paths[TERMINAL_ITEM]["get"]["parameters"]
        }
        wait = parameters["wait_seconds"]
        self.assertEqual(wait["in"], "query")
        self.assertEqual(wait["type"], "integer")
        # gRPC-Gateway emits no minimum/maximum for query parameters, so the
        # bound must stay visible in the description instead.
        self.assertNotIn("maximum", wait)
        self.assertIn(str(MAX_WAIT_SECONDS), wait["description"])
        self.assertIn("Zero returns immediately", wait["description"])

    def test_output_is_never_documented_as_html(self) -> None:
        description = self.definitions["v1AgentHostTerminalOutput"]["properties"][
            "data"
        ]["description"]
        self.assertIn("base64", description)
        self.assertNotIn("text/html", description)

    def test_terminal_responses_expose_no_reusable_credentials(self) -> None:
        for name in (
            "v1AgentHostTerminal",
            "v1AgentHostTerminalTarget",
            "v1AgentHostTerminalOutput",
            "v1WriteAgentHostTerminalResponse",
        ):
            properties = self.definitions[name].get("properties", {})
            for field in properties:
                with self.subTest(definition=name, field=field):
                    self.assertNotIn("secret", field)
                    self.assertNotIn("token", field)
                    self.assertNotIn("credential", field)
                    self.assertNotIn("password", field)


if __name__ == "__main__":
    unittest.main()
