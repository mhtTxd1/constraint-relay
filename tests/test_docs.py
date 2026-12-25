"""Check both GitHub landing pages against the dashboard capture and local links."""
from hashlib import sha256
import json
from pathlib import Path
import re
import unittest
from urllib.parse import unquote, urlsplit

from constraint_relay import __version__


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
READMES = (ROOT / "README.md", ROOT / "README.zh-CN.md")


class ReadmeTests(unittest.TestCase):
    def test_images_from_current_demo(self):
        refresh = "Run node tests/browser.cjs --screenshots in a checkout with Playwright and CJK fonts."
        record = json.loads((DOCS / "screenshots.json").read_text("utf-8"))
        self.assertEqual(record["version"], __version__, refresh)
        for name, digest in record["files"].items():
            with self.subTest(image=name):
                png = (DOCS / name).read_bytes()
                self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(sha256(png).hexdigest(), digest, refresh)
        for readme in READMES:
            page = readme.read_text("utf-8")
            self.assertIn('srcset="docs/overview-dark.png"', page)
            self.assertIn('src="docs/overview-light.png"', page)
            self.assertEqual(set(re.findall(r'docs/([\w.-]+\.png)', page)), set(record["files"]))

    def test_local_readme_links(self):
        for readme in READMES:
            page = readme.read_text("utf-8")
            links = re.findall(r'(?:srcset|src|href)="([^"]+)"', page)
            links += re.findall(r'\]\(([^)]+)\)', page)
            for link in links:
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                with self.subTest(readme=readme.name, link=link):
                    target = (ROOT / unquote(url.path)) if url.path else readme
                    self.assertTrue(target.is_file())
                    if url.fragment:
                        self.assertIn(f'name="{url.fragment}"', target.read_text("utf-8"))
