import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_links


class AnchorCacheTests(unittest.TestCase):
    def test_parses_each_target_once_per_scan(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "README.md").write_text(
                "[one](guide.md#first) [two](./guide.md#second) [broken](guide.md#missing)",
                encoding="utf-8",
            )
            guide = root / "guide.md"
            guide.write_text("# First\n# Second\n", encoding="utf-8")
            with patch.object(check_links, "anchors", wraps=check_links.anchors) as parse:
                self.assertEqual(check_links.check(root), ["README.md: missing anchor guide.md#missing"])
                self.assertEqual(parse.call_count, 1)
            guide.write_text("# First\n# Second\n# Missing\n", encoding="utf-8")
            self.assertEqual(check_links.check(root), [])


    def test_linked_svg_is_parsed_once_including_asset_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assets = root / "assets"
            assets.mkdir()
            icon = assets / "icon.svg"
            icon.write_text('<svg><g id="first"/><g id="second"/></svg>', encoding="utf-8")
            (root / "README.md").write_text(
                "[one](assets/icon.svg#first) [two](./assets/icon.svg#second)", encoding="utf-8",
            )
            with patch.object(check_links.ET, "parse", wraps=check_links.ET.parse) as parse:
                self.assertEqual(check_links.check(root), [])
                self.assertEqual(parse.call_count, 1)
            icon.write_text("<svg>", encoding="utf-8")
            self.assertTrue(any("invalid SVG target" in error for error in check_links.check(root)))
