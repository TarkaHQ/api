import unittest

from validate_openapi import INFERENCE_PATH, INFERENCE_V2_OPENAPI_PATH, load


class StreamingTranscriptionTests(unittest.TestCase):
    def test_authenticated_websocket_agrees_across_aliases(self):
        stable = load(INFERENCE_PATH)
        legacy = load(INFERENCE_V2_OPENAPI_PATH)
        route = "/audio/transcriptions/stream"
        operation = stable["paths"]["/v1" + route]["get"]
        self.assertEqual(operation, legacy["paths"]["/v2" + route]["get"])
        for contract in (stable, legacy):
            self.assertEqual(operation.get("security", contract["security"]), [{"bearerAuth": []}])
        parameters = {p["name"]: p for p in operation["parameters"]}
        self.assertEqual(set(parameters), {"model", "language"})
        self.assertTrue(parameters["model"]["required"])
        self.assertEqual(parameters["model"]["schema"]["enum"], ["shrota-swara", "shrota-tiny-v9"])
        self.assertEqual(parameters["language"]["schema"]["default"], "ne")
        schema = "TranscriptionStreamEvent"
        self.assertEqual(operation["responses"]["101"]["x-websocket-message"],
                         {"$ref": "#/components/schemas/" + schema})
        event = stable["components"]["schemas"][schema]
        self.assertEqual(event, legacy["components"]["schemas"][schema])
        result, error = event["oneOf"]
        self.assertEqual(result["properties"]["type"]["enum"], ["ready", "partial", "final"])
        self.assertEqual(result["properties"]["duration"]["maximum"], 120)
        self.assertEqual(error["properties"]["type"]["const"], "error")
