"""Validate the plugin config schema and version constants."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.constants import PLUGIN_VERSION  # noqa: E402


class SchemaTest(unittest.TestCase):
    def test_schema_is_valid_json(self) -> None:
        schema = json.loads((PROJECT_ROOT / "_conf_schema.json").read_text("utf-8"))
        self.assertIn("novel", schema)
        self.assertIn("pixiv", schema)
        self.assertEqual(schema["novel"]["type"], "object")

    def test_version_matches_metadata(self) -> None:
        import yaml

        metadata = yaml.safe_load(
            (PROJECT_ROOT / "metadata.yaml").read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["version"], PLUGIN_VERSION)


if __name__ == "__main__":
    unittest.main()
