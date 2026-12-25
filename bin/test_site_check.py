import shutil
import tempfile
import unittest
from pathlib import Path

import site_check

ROOT = Path(__file__).resolve().parent.parent


class SiteCheckTest(unittest.TestCase):
    def test_relative_link_on_not_found_page_is_reported(self):
        with tempfile.TemporaryDirectory() as scratch:
            site = Path(scratch) / "site"
            shutil.copytree(ROOT, site, ignore=shutil.ignore_patterns(".git", "bin"))
            page = site / "404.html"
            page.write_text(
                page.read_text(encoding="utf-8").replace('href="/impressum.html"', 'href="impressum.html"'),
                encoding="utf-8",
            )

            self.assertEqual(
                site_check.problems(site),
                ["404.html: relative URL breaks on nested paths: impressum.html"],
            )
