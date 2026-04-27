import unittest
from unittest.mock import patch

from app.ui.theme import build_case_file_css, inject_case_file_theme


class BuildCaseFileCssTests(unittest.TestCase):
    def test_build_case_file_css_contains_case_file_selectors(self) -> None:
        css = build_case_file_css()

        for selector in (
            ".pw-shell",
            ".pw-queue-card",
            ".pw-case-card",
            ".pw-section-title",
            ".pw-chip",
            ".pw-muted",
        ):
            self.assertIn(selector, css)


class InjectCaseFileThemeTests(unittest.TestCase):
    @patch("app.ui.theme.st.markdown")
    def test_inject_case_file_theme_injects_style_block(self, markdown_mock) -> None:
        inject_case_file_theme()

        markdown_mock.assert_called_once()
        args, kwargs = markdown_mock.call_args
        self.assertIn("<style>", args[0])
        self.assertIn(".pw-shell", args[0])
        self.assertTrue(kwargs["unsafe_allow_html"])


if __name__ == "__main__":
    unittest.main()
