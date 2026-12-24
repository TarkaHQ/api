"""Public behavior relied upon by billing clients."""

import json
from pathlib import Path
import unittest


class BillingDocuments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        file = Path(__file__).resolve().parents[1] / "openapi/tarka-billing-v1.openapi.json"
        cls.spec = json.loads(file.read_text())
        cls.schemas = cls.spec["components"]["schemas"]
        cls.base = "/control/v1/orgs/{org_id}/billing/documents"

    def test_scoped_authenticated_downloads(self):
        self.assertEqual(self.spec["security"], [{"bearerAuth": []}])
        for path, item in self.spec["paths"].items():
            if not path.startswith(self.base):
                continue
            self.assertEqual(item["parameters"][0]["name"], "org_id")
            for key, op in item.items():
                if key != "parameters":
                    self.assertTrue(op.get("security", self.spec["security"]))
        for suffix, verb, mime in [
            ("/{document_id}/download", "post", "application/pdf"),
            ("/exports/{export_id}", "get", "application/zip"),
        ]:
            item = self.spec["paths"][self.base + suffix]
            self.assertEqual(set(item), {"parameters", verb})
            content = item[verb]["responses"]["200"]["content"]
            self.assertEqual(content[mime]["schema"]["format"], "binary")

    def test_snapshot_includes_optional_buyer_fields(self):
        snapshot = self.schemas["BillingBuyerSnapshot"]
        buyer = self.schemas["BillingBuyer"]["properties"]
        for key, field in buyer.items():
            self.assertEqual(snapshot["properties"][key]["type"], field["type"])
        self.assertNotIn("request_tds", snapshot["required"])
        self.assertEqual(snapshot["properties"]["request_tds"]["type"], "boolean")

    def test_amounts_and_evidence(self):
        self.assertEqual(self.schemas["BillingBuyer"]["properties"]["pan"]["type"], "string")
        for checkout in ["ESewaCheckout", "KhaltiCheckout"]:
            schema = self.schemas[checkout]
            self.assertNotIn("tds_minor", schema["required"])
            self.assertIn("document_profile_id", schema["properties"])
            self.assertNotIn("multipleOf", schema["properties"]["total_minor"])
        cert = self.schemas["WithholdingSubmission"]["properties"]
        self.assertEqual(cert["pdf_base64"]["contentMediaType"], "application/pdf")
        self.assertEqual(cert["document_ids"]["maxItems"], 100)
        self.assertNotIn("url", self.schemas["BillingDocument"]["properties"])


if __name__ == "__main__":
    unittest.main()
