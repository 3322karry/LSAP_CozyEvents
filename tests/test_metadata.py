"""Validate the AstrBot plugin metadata contract."""

import sys
import unittest
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.constants import PLUGIN_VERSION  # noqa: E402

REQUIRED_FIELDS = ("name", "desc", "version", "author")


class MetadataTest(unittest.TestCase):
    """Check metadata.yaml against the current AstrBot requirements."""

    @classmethod
    def setUpClass(cls) -> None:
        metadata_path = PROJECT_ROOT / "metadata.yaml"
        cls.metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8"))

    def test_required_fields_are_non_empty_strings(self) -> None:
        self.assertIsInstance(self.metadata, dict)
        for field in REQUIRED_FIELDS:
            value = self.metadata.get(field)
            self.assertIsInstance(value, str, field)
            self.assertTrue(value.strip(), field)

    def test_plugin_name_convention(self) -> None:
        name = self.metadata["name"]
        self.assertTrue(name.startswith("astrbot_plugin_"))
        self.assertEqual(name, name.lower())
        self.assertTrue(name.isidentifier())
        self.assertNotIn(" ", name)

    def test_version_is_semver_like(self) -> None:
        version = self.metadata["version"]
        parts = version.split(".")
        self.assertGreaterEqual(len(parts), 2)
        self.assertTrue(all(part.isdigit() for part in parts[:2]))
        self.assertEqual(version, PLUGIN_VERSION)

    def test_astrbot_version_range(self) -> None:
        self.assertEqual(self.metadata["astrbot_version"], ">=4.29.4,<5")

    def test_repo_matches_project(self) -> None:
        self.assertEqual(
            self.metadata["repo"],
            "https://github.com/3322karry/LSAP_CozyEvents",
        )


if __name__ == "__main__":
    unittest.main()
