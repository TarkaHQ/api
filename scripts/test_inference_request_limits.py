from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from strict_json import load_json_object


ROOT = Path(__file__).resolve().parents[1]
AUTHORED_CONTRACTS = (
    ROOT / "openapi" / "tarka-inference-v1.openapi.json",
    ROOT / "openapi" / "tarka-inference-v2.openapi.json",
)
GENERATED_CONTRACT = ROOT / "openapi" / "tarka-inference-v1.swagger.json"

TYPED_FIELD_LIMITS = {
    "ChatCompletionRequest": {
        "max_tokens": {"minimum": 1, "maximum": 393216},
        "max_completion_tokens": {"minimum": 1, "maximum": 393216},
        "n": {"minimum": 1, "maximum": 8},
    },
    "OCRRequest": {
        "max_tokens": {"minimum": 1, "maximum": 32768},
    },
    "SpeechRequest": {
        "input": {"minLength": 1, "maxLength": 4096},
        "instructions": {"maxLength": 4096},
    },
    "VoiceCloneRequest": {
        "name": {"minLength": 1, "maxLength": 255},
        "consent_signed_by": {"minLength": 1, "maxLength": 255},
    },
}

AUTHORED_ONLY_FIELD_LIMITS = {
    "ResponseCreateRequest": {
        "max_output_tokens": {"minimum": 1, "maximum": 393216},
    },
}

UTF8_BYTE_LIMITS = {
    "SpeechRequest": {"input": 4096, "instructions": 4096},
    "VoiceCloneRequest": {"name": 255, "consent_signed_by": 255},
}

GENERATED_ONLY_LIMITS = {
    "v1VoiceCloneRequest": {
        "filename": {"maxLength": 255},
        "content_type": {"maxLength": 255},
    }
}


def assert_limits(
    testcase: unittest.TestCase,
    schemas: dict[str, Any],
    limits: dict[str, dict[str, dict[str, int]]],
    *,
    generated: bool,
) -> None:
    for schema_name, fields in limits.items():
        resolved_name = f"v1{schema_name}" if generated else schema_name
        properties = schemas[resolved_name]["properties"]
        for field_name, expected in fields.items():
            with testcase.subTest(schema=resolved_name, field=field_name):
                field = properties[field_name]
                for keyword, value in expected.items():
                    testcase.assertEqual(field.get(keyword), value)


class InferenceRequestLimitContractTests(unittest.TestCase):
    def test_authored_contracts_publish_server_enforced_limits(self) -> None:
        for path in AUTHORED_CONTRACTS:
            with self.subTest(path=path.name):
                document = load_json_object(path)
                schemas = document["components"]["schemas"]
                assert_limits(self, schemas, TYPED_FIELD_LIMITS, generated=False)
                assert_limits(
                    self,
                    schemas,
                    AUTHORED_ONLY_FIELD_LIMITS,
                    generated=False,
                )
                sample = document["components"]["schemas"]["VoiceCloneRequest"][
                    "properties"
                ]["sample"]
                self.assertEqual(sample.get("x-tarka-max-bytes"), 30 * 1024 * 1024)
                for schema_name, fields in UTF8_BYTE_LIMITS.items():
                    properties = document["components"]["schemas"][schema_name][
                        "properties"
                    ]
                    for field_name, expected in fields.items():
                        with self.subTest(
                            path=path.name, schema=schema_name, field=field_name
                        ):
                            self.assertEqual(
                                properties[field_name].get("x-tarka-max-bytes"),
                                expected,
                            )

    def test_unlimited_images_and_inline_only_ocr(self) -> None:
        for version, path in enumerate(AUTHORED_CONTRACTS, 1):
            paths = load_json_object(path)["paths"]
            for route, part in (("chat/completions", "image_url.url"), ("responses", "input_image")):
                desc = paths[f"/v{version}/{route}"]["post"]["description"]
                for term in (part, "eligible paid seat key", "deepseek-v4.1-flash",
                             "100 PNG, JPEG or WebP", "public HTTPS URL", "20 MiB before encoding",
                             "128 MiB including base64", "8 MiB of non-image content"):
                    self.assertIn(term, desc)
                if route == "chat/completions":
                    self.assertIn("OCR requests require utilities scope and reject remote image URLs", desc)

    def test_only_exact_flash_alias_has_a_larger_request_ceiling(self) -> None:
        for path in AUTHORED_CONTRACTS:
            schemas = load_json_object(path)["components"]["schemas"]
            for name, fields in (
                ("ChatCompletionRequest", ("max_tokens", "max_completion_tokens")),
                ("ResponseCreateRequest", ("max_output_tokens",)),
            ):
                with self.subTest(path=path.name, schema=name):
                    schema = schemas[name]
                    self.assertIn("model", schema["required"])
                    self.assertEqual(schema["if"], {
                        "required": ["model"],
                        "properties": {"model": {"const": "deepseek-v4.1-flash"}},
                    })
                    self.assertEqual(schema["else"], {
                        "properties": {field: {"maximum": 32768} for field in fields},
                    })
                    for field in fields:
                        prop = schema["properties"][field]
                        self.assertEqual(prop["type"], "integer")
                        self.assertNotIn(field, schema["required"])
                        self.assertNotIn("default", prop)
                        self.assertIn("eligible deepseek-v4.1-flash", prop["description"])
                    self.assertNotIn("if", schemas["OCRRequest"])

    def test_native_contract_documents_conditional_limits(self) -> None:
        # Swagger 2 cannot express the model conditional. Preserve the integer
        # wire types and spell out both bounds for generated client users.
        doc = load_json_object(GENERATED_CONTRACT)
        chat = doc["definitions"]["v1ChatCompletionRequest"]
        for field in ("max_tokens", "max_completion_tokens"):
            prop = chat["properties"][field]
            self.assertEqual(prop["format"], "int32")
            self.assertNotIn("default", prop)
            self.assertNotIn(field, chat.get("required", []))
            self.assertIn("eligible deepseek-v4.1-flash", prop["description"])
            self.assertIn("32,768", prop["description"])
        for version in ("v1", "v2"):
            post = doc["paths"][f"/{version}/responses"]["post"]
            self.assertIn("body.max_output_tokens", post["description"])
            self.assertIn("eligible deepseek-v4.1-flash", post["description"])
            self.assertIn("393,216", post["description"])
            self.assertIn("32,768", post["description"])

    def test_generated_contract_preserves_typed_rpc_limits(self) -> None:
        document = load_json_object(GENERATED_CONTRACT)
        definitions = document["definitions"]
        assert_limits(self, definitions, TYPED_FIELD_LIMITS, generated=True)
        for schema_name, fields in GENERATED_ONLY_LIMITS.items():
            properties = definitions[schema_name]["properties"]
            for field_name, expected in fields.items():
                with self.subTest(schema=schema_name, field=field_name):
                    for keyword, value in expected.items():
                        self.assertEqual(properties[field_name].get(keyword), value)


if __name__ == "__main__":
    unittest.main()
