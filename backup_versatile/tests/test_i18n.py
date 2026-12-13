import os

import polib

from odoo.tests.common import BaseCase

MODULE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N_DIR = os.path.join(MODULE_DIR, "i18n")


class TestTranslations(BaseCase):
    """Guard the shipped translation files against drift and loader crashes."""

    def _entries(self, filename):
        path = os.path.join(I18N_DIR, filename)
        self.assertTrue(os.path.isfile(path), f"missing translation file {path}")
        return polib.pofile(path)

    def test_turkish_translation_has_no_empty_terms(self):
        empty = [entry.msgid for entry in self._entries("tr.po") if not entry.msgstr]
        self.assertFalse(empty, f"untranslated terms: {empty}")

    def test_entries_carry_the_module_comment(self):
        # TranslateImporter reads the ``module: <name>`` comment of every entry
        # and fails with an AttributeError when one is missing, so a po without
        # it breaks the module install on a database with this language active.
        for filename in ("tr.po", "backup_versatile.pot"):
            for entry in self._entries(filename):
                comments = (entry.comment or "").splitlines()
                self.assertIn(
                    "module: backup_versatile",
                    comments,
                    f"{filename}: entry {entry.msgid!r} has no module comment",
                )

    def test_translation_covers_the_template(self):
        translated = {entry.msgid for entry in self._entries("tr.po")}
        template = {entry.msgid for entry in self._entries("backup_versatile.pot")}
        self.assertEqual(translated, template)

    def test_known_term_is_translated(self):
        terms = {entry.msgid: entry.msgstr for entry in self._entries("tr.po")}
        self.assertEqual(
            terms.get("Please select a provider first."),
            "Lütfen önce bir sağlayıcı seçin.",
        )
