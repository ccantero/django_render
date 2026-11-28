import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

REPO_ROOT = Path(__file__).resolve().parents[1]

DARK_BG = "#000000"
DARK_SURFACE = "#1a1d21"
DARK_TEXT = "#f8f9fa"
DARK_MUTED = "#adb5bd"
DARK_BORDER = "#495057"
DARK_LINK = "#9ec5ff"
DARK_NAVBAR = "#343a40"

LIGHT_BG = "#ffffff"
LIGHT_SURFACE = "#ffffff"
LIGHT_TEXT = "#212529"
LIGHT_MUTED = "#5f6f82"
LIGHT_BORDER = "#dee2e6"
LIGHT_LINK = "#0b57d0"
LIGHT_NAVBAR = "#f8f9fa"


def _rule_bodies(css, selector):
    bodies = []
    for chunk in css.split("}"):
        if "{" not in chunk:
            continue
        selectors, body = chunk.split("{", 1)
        parts = [part.strip() for part in selectors.split(",")]
        if selector in parts:
            bodies.append(body)
    return bodies


class ThemeStylesheetTests(SimpleTestCase):
    def test_master_css_defines_theme_variables_and_light_scheme(self):
        css = (REPO_ROOT / "static/core/css/master.css").read_text(encoding="utf-8")
        default, light = css.split("@media (prefers-color-scheme: light)", 1)

        for name, value in {
            "--bg": DARK_BG,
            "--surface": DARK_SURFACE,
            "--text": DARK_TEXT,
            "--muted": DARK_MUTED,
            "--border": DARK_BORDER,
            "--link": DARK_LINK,
            "--navbar": DARK_NAVBAR,
        }.items():
            self.assertIn(f"{name}: {value}", default)

        for name, value in {
            "--bg": LIGHT_BG,
            "--surface": LIGHT_SURFACE,
            "--text": LIGHT_TEXT,
            "--muted": LIGHT_MUTED,
            "--border": LIGHT_BORDER,
            "--link": LIGHT_LINK,
            "--navbar": LIGHT_NAVBAR,
        }.items():
            self.assertIn(f"{name}: {value}", light)

        self.assertIn("background-color: var(--bg)", css)
        self.assertIn("color: var(--text)", css)
        self.assertNotIn("background-color: black", css)
        self.assertNotIn("background-color: white", css)
        self.assertNotIn("background-color: #fff", css)

        card = css[css.index(".dashboard-page .card"):]
        card = card[:card.index("}")]
        self.assertIn("background-color: var(--surface)", card)
        self.assertIn("color: var(--text)", card)

        form = css[css.index(".form-control"):]
        form = form[:form.index("}")]
        self.assertIn("background-color: var(--surface)", form)
        self.assertIn("color: var(--text)", form)

        table = css[css.index("tbody"):]
        table = table[:table.index("}")]
        self.assertIn("background-color: var(--surface)", table)
        self.assertIn("color: var(--text)", table)

        no_js = css[css.index("html.no-js"):]
        no_js = no_js[:no_js.index("}")]
        self.assertIn(".navbar-collapse", no_js)
        self.assertIn("display: flex !important", no_js)

    def test_passkey_login_card_and_page_set_explicit_color(self):
        css = (REPO_ROOT / "static/profile/passkeys.css").read_text(encoding="utf-8")

        login_card = _rule_bodies(css, ".passkey-login-card")
        self.assertTrue(any("color: var(--text)" in body for body in login_card))
        self.assertTrue(any("background: var(--surface)" in body for body in login_card))
        self.assertTrue(any("color: var(--text)" in body for body in _rule_bodies(css, ".passkey-login-card h1")))
        self.assertTrue(any("color: var(--text)" in body for body in _rule_bodies(css, ".passkey-login-card label")))

        page = _rule_bodies(css, ".passkey-page")
        self.assertTrue(any("color: var(--text)" in body for body in page))
        self.assertTrue(any("background-color: var(--bg)" in body for body in page))

    def test_galeno_form_uses_theme_variables(self):
        css = (REPO_ROOT / "prescriptions/static/prescriptions/form.css").read_text(encoding="utf-8")

        self.assertIn("var(--text)", css)
        self.assertIn("var(--bg)", css)
        self.assertIn("var(--surface)", css)
        self.assertIn("var(--muted)", css)
        self.assertIn("var(--border)", css)
        self.assertNotIn("#e8eef8", css)
        self.assertNotIn("#f3f6fb", css)


class BaseShellTests(SimpleTestCase):
    def test_base_renders_language_charset_theme_and_navbar(self):
        response = self.client.get(reverse("home"))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertRegex(html, r'<html[^>]*\blang="es"')
        self.assertRegex(html, r'<html[^>]*\bclass="no-js"')
        self.assertIn('<meta name="viewport" content="width=device-width, initial-scale=1">', html)
        self.assertIn('<meta name="color-scheme" content="dark light">', html)
        self.assertIn(
            f'<meta name="theme-color" content="{DARK_NAVBAR}" media="(prefers-color-scheme: dark)">',
            html,
        )
        self.assertIn(
            f'<meta name="theme-color" content="{LIGHT_NAVBAR}" media="(prefers-color-scheme: light)">',
            html,
        )
        self.assertIn('class="navbar-toggler"', html)
        self.assertIn('aria-controls="navbar-menu"', html)
        self.assertIn('aria-expanded="false"', html)
        self.assertIn('id="navbar-menu"', html)
        self.assertIn('class="collapse navbar-collapse"', html)
        self.assertIn("core/js/navbar.js", html)
        self.assertNotIn("navbar-right", html)
        self.assertIn("bootstrap/4.3.1/js/bootstrap.min.js", html)

        head = html.split("<head>", 1)[1].split("</head>", 1)[0]
        self.assertTrue(head.lstrip().startswith('<meta charset="utf-8">'))

        script_path = REPO_ROOT / "static/core/js/navbar.js"
        self.assertTrue(script_path.is_file())
        script = script_path.read_text(encoding="utf-8")
        self.assertIn('classList.remove("no-js")', script)
        self.assertIn('classList.toggle("show")', script)
        self.assertIn("aria-expanded", script)


class AboutAndCalculatorTests(TestCase):
    def test_aboutme_renders_one_document_without_bootstrap_4_0_0(self):
        response = self.client.get(reverse("aboutMe"))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(re.findall(r"<html\b", html, flags=re.IGNORECASE)), 1)
        self.assertEqual(len(re.findall(r"<head\b", html, flags=re.IGNORECASE)), 1)
        self.assertEqual(len(re.findall(r"<body\b", html, flags=re.IGNORECASE)), 1)
        self.assertNotIn("bootstrap@4.0.0", html)
        self.assertNotIn("jquery", html.lower())
        self.assertIn("bootstrap/4.3.1/css/bootstrap.min.css", html)
        self.assertIn("Cristhian Cantero", html)
        self.assertIn("Application Developer Lead", html)
        self.assertIn("cantero.cristhian@gmail.com", html)
        self.assertIn("core/css/aboutmestyle.css", html)

    def test_calculator_form_shows_spanish_amount_labels(self):
        response = self.client.get(reverse("currencyconverter:calculadora"))
        html = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertIn(">Monto cuota (UVA)<", html)
        self.assertIn(">Monto deuda (UVA)<", html)
        self.assertNotIn(">Monto cuota<", html)
        self.assertNotIn(">Monto deuda<", html)
        self.assertNotIn(">Amount cuota<", html)
        self.assertNotIn(">Amount deuda<", html)


class ManifestThemeTests(SimpleTestCase):
    def test_manifest_returns_dark_theme_colors(self):
        response = self.client.get("/currencyconverter/manifest.json")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["background_color"], DARK_BG)
        self.assertEqual(payload["theme_color"], DARK_NAVBAR)


class DashboardCardStyleTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = get_user_model().objects.create_user(
            email="theme@example.com",
            password="TestPassword123",
            name="Theme User",
        )
        self.client.force_login(self.user)

    def test_churn_exit_status_and_operational_kpis_render_card_styling(self):
        from unittest.mock import patch

        from dashboard.services.operational_kpis import OperationalKpiFilters

        exit_context = {"data_error": None, "position_exit_status": {"rows": []}}
        churn_context = {
            "data_error": None,
            "churn_summary": {
                "reentries_under_15m_24h": 0,
                "reentries_under_15m_48h": 0,
                "economically_questionable_count": 0,
                "rows": [],
            },
        }
        kpi_context = {
            "filters": OperationalKpiFilters(churn_threshold_minutes=60),
            "strategy_summary": [],
            "hold_time": {
                "average_hold_duration": None,
                "median_hold_duration": None,
                "shortest_hold_duration": None,
                "longest_hold_duration": None,
                "closed_under_15m_count": 0,
                "buckets": {},
            },
            "churn": {
                "eligible_filled_sell_count": 0,
                "same_symbol_reentry_count": 0,
                "same_symbol_reentry_frequency": None,
                "stop_loss_reentry_churn_count": 0,
                "by_strategy_version": [],
            },
            "fee_efficiency": {
                "total_normalized_fees": 0,
                "gross_profit": 0,
                "net_realized_pnl": 0,
                "by_symbol": [],
            },
            "data_error": None,
        }

        with patch("dashboard.views.get_exit_status_context") as exit_status, patch(
            "dashboard.views.get_churn_context"
        ) as churn, patch("dashboard.views.get_operational_kpis_context") as kpis:
            exit_status.return_value.context = exit_context
            churn.return_value.context = churn_context
            kpis.return_value.context = kpi_context
            pages = [
                self.client.get(reverse("dashboard_exit_status")),
                self.client.get(reverse("dashboard_churn")),
                self.client.get(reverse("dashboard_operational_kpis")),
            ]

        css = (REPO_ROOT / "static/core/css/master.css").read_text(encoding="utf-8")
        card = css[css.index(".dashboard-page .card"):]
        card = card[:card.index("}")]
        self.assertIn("background-color: var(--surface)", card)
        self.assertIn("color: var(--text)", card)

        for response in pages:
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "dashboard-page")
            self.assertContains(response, 'class="card')
