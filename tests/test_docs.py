"""Check both GitHub landing pages against the dashboard capture and local links."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from constraint_relay import __version__
from constraint_relay.dashboard import FILES, SAMPLES, STATIC

DOCS = ROOT / "docs"
READMES = (ROOT / "README.md", ROOT / "README.zh-CN.md")


def dashboard_fingerprint():
    """Catch changes between releases, including demo scripts and both background images."""
    digest = sha256(json.dumps(SAMPLES, ensure_ascii=False).encode("utf-8"))
    for name, kind in sorted(FILES.values()):
        data = (STATIC / name).read_bytes()
        if kind != "image/webp":
            data = data.replace(b"\r\n", b"\n")
        digest.update(name.encode("utf-8"))
        digest.update(sha256(data).digest())
    return digest.hexdigest()


class ReadmeTests(unittest.TestCase):
    def test_images_from_current_demo(self):
        refresh = "Run node tests/browser.cjs --screenshots in a checkout with Playwright and CJK fonts."
        record = json.loads((DOCS / "screenshots.json").read_text("utf-8"))
        self.assertEqual(record["version"], __version__, refresh)
        self.assertEqual(record.get("dashboard"), dashboard_fingerprint(), refresh)
        self.assertEqual(set(record["files"]), {
            "overview-light.png", "overview-dark.png", "dashboard.png", "changes.png", "checks.png", "handoff.png", "preferences.png", "assist.png"})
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

    def test_local_document_links(self):
        for readme in (*READMES, *DOCS.glob("guide*.md"), *DOCS.glob("review*.md"), *DOCS.glob("comparison*.md")):
            page = readme.read_text("utf-8")
            links = re.findall(r'(?:srcset|src|href)="([^"]+)"', page)
            links += re.findall(r'\]\(([^)]+)\)', page)
            for link in links:
                url = urlsplit(link)
                if url.scheme or url.netloc:
                    continue
                with self.subTest(readme=readme.name, link=link):
                    target = (readme.parent / unquote(url.path)) if url.path else readme
                    self.assertTrue(target.is_file())
                    if url.fragment:
                        self.assertIn(f'name="{url.fragment}"', target.read_text("utf-8"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--fingerprint"]:
        print(dashboard_fingerprint())
    else:
        unittest.main()
