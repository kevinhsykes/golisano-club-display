"""Hover cards and (i) popovers (web/cards.js): what a card shows must exist.

A glossary term's card reads GLOSSARY in web/site.js, so a page that names a term the glossary does not
have would show nothing on hover or tap. A method note folds into an (i) button whose card title is the
note's data-label, so every folded note needs one.
"""
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
PAGES = [p for p in sorted(WEB.glob("*.html")) if p.name not in ("tv.html", "board.html", "screens.html")]


def glossary_keys() -> set[str]:
    src = (WEB / "site.js").read_text(encoding="utf-8")
    body = src[src.index("export const GLOSSARY = {"):]
    body = body[:body.index("\n};")]
    return set(re.findall(r"^\s+([a-z0-9]+): \[", body, re.M))


class GlossaryTerms(unittest.TestCase):
    def test_every_term_a_page_names_is_in_the_glossary(self):
        keys = glossary_keys()
        self.assertGreater(len(keys), 20)
        missing = []
        for page in PAGES:
            html = page.read_text(encoding="utf-8")
            used = set(re.findall(r'data-learn="([a-z0-9]+)"', html)) | set(re.findall(r"term\('([a-z0-9]+)'", html))
            missing += [f"{page.name}: {k}" for k in sorted(used - keys)]
        self.assertEqual(missing, [], "terms with no glossary entry show an empty card")


class MethodNotes(unittest.TestCase):
    def test_every_folded_note_has_a_card_title(self):
        bad = []
        for page in PAGES:
            for tag in re.findall(r'<p class="note method"[^>]*>', page.read_text(encoding="utf-8")):
                if "data-label=" not in tag:
                    bad.append(f"{page.name}: {tag}")
        self.assertEqual(bad, [])

    def test_cards_are_installed_on_every_page_with_the_top_bar(self):
        site = (WEB / "site.js").read_text(encoding="utf-8")
        self.assertIn("import { installCards } from './cards.js';", site)
        self.assertRegex(site, r"installKeys\(\);\n  installCards\(\);")
        self.assertTrue((WEB / "cards.js").exists())


if __name__ == "__main__":
    unittest.main()
