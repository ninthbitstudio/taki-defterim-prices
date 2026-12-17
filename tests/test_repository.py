"""Guards of the repository itself: pinned actions, no secrets, no network code outside http.py, required files."""

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
SHA_PIN = re.compile(r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}( #.*)?$")


class WorkflowTest(unittest.TestCase):
    def test_expected_workflows_exist(self):
        names = {p.name for p in WORKFLOWS}
        self.assertTrue({"update-prices.yml", "backfill.yml", "ci.yml"} <= names)

    def test_every_action_is_pinned_to_a_commit_sha(self):
        uses = [
            line.split("uses:", 1)[1].strip()
            for path in WORKFLOWS
            for line in path.read_text(encoding="utf-8").splitlines()
            if "uses:" in line
        ]
        self.assertTrue(uses)
        for reference in uses:
            self.assertRegex(reference, SHA_PIN, reference)

    def test_no_secrets_and_least_privilege(self):
        for path in WORKFLOWS:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("secrets.", text, path.name)
            self.assertRegex(text, r"(?m)^permissions:", path.name)

    def test_schedule_matches_the_design(self):
        text = (ROOT / ".github" / "workflows" / "update-prices.yml").read_text(encoding="utf-8")
        for cron in ("23 6 * * 1-6", "37 15 * * 1-5", "13 19 * * 1-5"):
            self.assertIn(f'"{cron}"', text)
        self.assertIn("workflow_dispatch", text)

    def test_dependabot_covers_actions(self):
        self.assertIn("github-actions", (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))


class RepositoryContentTest(unittest.TestCase):
    def test_license_files_exist(self):
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        data_license = (ROOT / "DATA_LICENSE.md").read_text(encoding="utf-8")
        self.assertIn("Source: ECB statistics", data_license)
        self.assertIn("CC0", data_license)

    def test_readme_names_the_sources(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in ("European Central Bank", "fawazahmed0/exchange-api", "CC0", "not investment advice"):
            self.assertIn(needle, readme)

    def test_only_http_module_touches_the_network(self):
        for path in (ROOT / "price_service").glob("*.py"):
            if path.name == "http.py":
                continue
            text = path.read_text(encoding="utf-8")
            for forbidden in ("urllib.request", "import socket", "import requests", "http.client"):
                self.assertNotIn(forbidden, text, f"{path.name} must not use {forbidden}")

    def test_scripts_use_only_the_standard_library(self):
        allowed = {
            "__future__", "argparse", "csv", "collections", "concurrent", "dataclasses", "datetime", "decimal",
            "hashlib", "io", "json", "os", "pathlib", "re", "sys", "time", "urllib", "xml", "zipfile",
        }
        for path in (ROOT / "price_service").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    modules = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    modules = [(node.module or "").split(".")[0]]
                else:
                    continue
                for module in modules:
                    self.assertIn(module, allowed, f"{path.name}: {module}")

    def test_no_secrets_in_scripts(self):
        for path in list((ROOT / "price_service").glob("*.py")) + list(WORKFLOWS):
            text = path.read_text(encoding="utf-8").lower()
            for needle in ("api_key", "apikey", "password"):
                self.assertNotIn(needle, text, path.name)


class HttpTest(unittest.TestCase):
    def test_plain_http_is_refused_without_a_request(self):
        from price_service.http import SourceError, http_get

        with self.assertRaises(SourceError):
            http_get("http://example.invalid/x")


if __name__ == "__main__":
    unittest.main()
