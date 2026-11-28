import re
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.test import RequestFactory, TestCase
from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APIClient

from rest_framework import status

from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from currencyconverter.models import Currency, ExchangeRate
from currencyconverter.serializers import CurrencySerializer, CurrencyDetailSerializer

REPO_ROOT = Path(__file__).resolve().parents[1]
QUOTE_AT = datetime(2026, 11, 28, 18, 0, tzinfo=dt_timezone.utc)
QUOTE_DATE = "28/11/2026"
CUOTA = "431820"
SALDO = "173281"
ARS_DISPLAY = "$ 863.640,00"
USD_OFFICIAL_DISPLAY = "US$ 86.640,50"
USD_BLUE_DISPLAY = "US$ 173.281,00"
UNSCOPED_THEME_COLOR = re.compile(
    r'<meta\s+name="theme-color"\s+content="#[0-9A-Fa-f]{6}"\s*>',
    re.IGNORECASE,
)

# Create your tests here.
class PublicTestViews(TestCase):
    def _create_rates(self, official=4, blue=2, uva=2, when=None, omit=()):
        when = when or QUOTE_AT
        ars = Currency.objects.create(key="ARS")
        usd = Currency.objects.create(key="USD")
        uva_currency = Currency.objects.create(key="UVA")
        specs = (
            ("USD_OFFICIAL", official, usd),
            ("USD_BLUE", blue, usd),
            ("ARS_UVA", uva, uva_currency),
        )
        for key, quote, denominator in specs:
            if key in omit or quote is None:
                continue
            ExchangeRate.objects.create(
                key=key,
                description=key,
                numerator=ars,
                denominator=denominator,
                last_quote=quote,
                last_update=when,
            )

    def _page(self, **params):
        return self.client.get(reverse("currencyconverter:calculadora"), params)

    def _html(self, response):
        return response.content.decode()

    def _amount(self, html, element_id):
        match = re.search(
            rf'id="{element_id}"[\s\S]*?class="calculator-amount-value">([^<]*)',
            html,
        )
        self.assertIsNotNone(match, html)
        return match.group(1).strip()

    def _rate_block(self, html, key):
        match = re.search(rf'data-rate="{key}"[\s\S]*?</div>', html)
        self.assertIsNotNone(match, html)
        return match.group(0)

    def _rates_region(self, html):
        start = html.find('aria-label="Valores usados para calcular"')
        self.assertGreaterEqual(start, 0, html)
        end = html.find("calculator-results-card", start)
        self.assertGreater(end, start, html)
        return html[start:end]

    def _assert_rates_region_has_no_date_or_source(self, html):
        region = self._rates_region(html)
        self.assertNotIn("Banco Ciudad", region)
        self.assertNotIn("dolarapi.com", region)
        self.assertNotRegex(region, r"\d{2}/\d{2}/\d{4}")
        self.assertNotIn("calculator-rate-date", region)
        self.assertNotIn("calculator-rate-source", region)
        return region

    def test_pwa_manifest_is_scoped_to_currencyconverter(self):
        response = self.client.get('/currencyconverter/manifest.json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        self.assertEqual(response.json()['scope'], '/currencyconverter/')
        self.assertEqual(
            response.json()['start_url'],
            '/currencyconverter/calculadora_uva/',
        )

    def test_pwa_service_worker_is_scoped_and_does_not_cache_dashboard(self):
        response = self.client.get('/currencyconverter/service-worker.js')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Content-Type'], 'application/javascript')
        self.assertNotIn("'/dashboard/'", response.content.decode())

    def test_public_currency_pages_link_to_pwa_manifest(self):
        response = self.client.get(reverse('currencyconverter:calculadora'))

        self.assertContains(response, 'rel="manifest"')
        self.assertContains(response, '/currencyconverter/manifest.json')

    def test_calculadora_has_responsive_pwa_shell(self):
        response = self.client.get(reverse('currencyconverter:calculadora'))

        self.assertContains(
            response,
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
        )
        self.assertContains(response, '<body class="calculator-page">')
        self.assertContains(response, 'static/core/css/calculator.css')
        self.assertContains(response, 'calculator-layout')
        self.assertContains(response, "id='navbar'")

    def test_calculadora_uva_no_authentication(self):
        self.client = APIClient()
        res = self.client.get(
            reverse('currencyconverter:calculadora')
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
    
    def test_calculadora_uva_no_authentication_with_parameters(self):
        #self.client = APIClient()
        res = self.client.get(
            reverse('currencyconverter:calculadora'),
            {
                'cuota':381.16,
                'saldo':63698.11
                }
        )
        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_calculadora_shows_current_usd_and_uva_values(self):
        when = datetime(2026, 3, 5, 15, 0, tzinfo=dt_timezone.utc)
        self._create_rates(official=1234.56, blue=1500.25, uva=987.65, when=when)

        response = self.client.get(reverse('currencyconverter:calculadora'))
        html = response.content.decode()

        self.assertContains(response, 'Valores usados')
        self.assertLess(html.find('data-rate="ARS_UVA"'), html.find('data-rate="USD_OFFICIAL"'))
        self.assertLess(html.find('data-rate="USD_OFFICIAL"'), html.find('data-rate="USD_BLUE"'))
        uva = self._rate_block(html, "ARS_UVA")
        official = self._rate_block(html, "USD_OFFICIAL")
        blue = self._rate_block(html, "USD_BLUE")
        self.assertIn("UVA", uva)
        self.assertIn("$ 987,65", uva)
        self.assertIn("USD oficial", official)
        self.assertIn("$ 1.234,56", official)
        self.assertIn("USD blue", blue)
        self.assertIn("$ 1.500,25", blue)
        self.assertNotContains(response, "$ 1234.56")
        self.assertNotContains(response, "$ 987.65")
        self._assert_rates_region_has_no_date_or_source(html)

    def test_get_currencies_no_authentication(self):
        self.client = APIClient()
        res = self.client.get('/currencyconverter/json/currencies/')

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
    
    def test_post_currency_no_authentication(self):
        self.client = APIClient()
        res = self.client.post('/currencyconverter/json/currencies/',
        {
            'key': 'EUR',
            'description': 'EURO Currency'
        }
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_delete_currency_no_authentication(self):
        payload = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }
        currency = Currency.objects.create(**payload)
        self.client = APIClient()
        res = self.client.delete(
            '/currencyconverter/json/currencies/', 
            args=[currency.key]
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_put_currency_no_authentication(self):
        payload = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }
        currency = Currency.objects.create(**payload)
        
        new_payload = {
            'description': 'EURO Currency - New Description'
        }

        self.client = APIClient()
        res = self.client.put(
            '/currencyconverter/json/currencies/', 
            **new_payload
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_patch_currency_no_authentication(self):
        payload = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }
        currency = Currency.objects.create(**payload)
        
        new_payload = {
            'description': 'EURO Currency - New Description'
        }

        self.client = APIClient()
        res = self.client.patch(
            '/currencyconverter/json/currencies/', 
            **new_payload
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_get_html_exchangerates_no_authentication(self):
        client = APIClient()
        res = client.get('/currencyconverter/exchangerates/')

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_get_exchangerates_no_authentication(self):
        client = APIClient()
        res = client.get('/currencyconverter/json/exchangerates/')

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_post_exchangerates_no_authentication(self):
        payload_1 = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }

        payload_2 = {
            'key': 'ARS',
            'description': 'EURO Currency'
        }

        currency_1 = Currency.objects.create(**payload_1)
        currency_2 = Currency.objects.create(**payload_2)

        payload_3 = {
            'key': 'ARS_EUR',
            'numerator': currency_1.key,
            'denominator': currency_2.key
        }


        self.client = APIClient()
        res = self.client.post('/currencyconverter/json/exchangerates/',
            payload_3,
            format='json'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)

    def test_calculadora_formulas_use_current_math_and_es_ar_html(self):
        self.assertEqual(431820 * 2, 863640)
        self.assertEqual(173281 * 2 / 4, 86640.5)
        self.assertEqual(173281 * 2 / 2, 173281)
        self._create_rates()

        response = self._page(cuota=CUOTA, saldo=SALDO)
        html = self._html(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(html.count("calculator-results-card"), 1)
        self.assertIn("Cuota mensual", html)
        self.assertIn("Deuda total", html)
        self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd"), USD_OFFICIAL_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd_blue"), USD_BLUE_DISPLAY)
        self.assertIn('id="amount_ars" class="calculator-amount calculator-amount-large"', html)
        self.assertIn('id="amount_usd" class="calculator-amount"', html)
        self.assertIn('id="amount_usd_blue" class="calculator-amount"', html)
        self.assertNotIn("calculator-amount-large", html.split('id="amount_usd"', 1)[1].split(">", 1)[0])
        self.assertNotIn("USD ( Oficial )", html)
        self.assertNotIn("USD ( Blue )", html)

    def test_missing_usd_blue_returns_200_without_blue_figure(self):
        self._create_rates(omit=("USD_BLUE",))

        response = self._page(cuota=CUOTA, saldo=SALDO)
        html = self._html(response)
        blue_rate = self._rate_block(html, "USD_BLUE")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd"), USD_OFFICIAL_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd_blue"), "no disponible")
        self.assertIn("no disponible", blue_rate)
        self.assertNotIn(QUOTE_DATE, blue_rate)
        self.assertNotIn("$", blue_rate)
        self._assert_rates_region_has_no_date_or_source(html)

    def test_usd_blue_zero_or_negative_quote_shows_no_disponible(self):
        self._create_rates()
        for quote in (0, -5):
            with self.subTest(quote=quote):
                ExchangeRate.objects.filter(key="USD_BLUE").update(last_quote=quote)
                response = self._page(cuota=CUOTA, saldo=SALDO)
                html = self._html(response)
                blue_rate = self._rate_block(html, "USD_BLUE")

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
                self.assertEqual(self._amount(html, "amount_usd"), USD_OFFICIAL_DISPLAY)
                self.assertEqual(self._amount(html, "amount_usd_blue"), "no disponible")
                self.assertIn("no disponible", blue_rate)
                self.assertNotIn(QUOTE_DATE, blue_rate)
                self.assertNotIn("$", blue_rate)
                self._assert_rates_region_has_no_date_or_source(html)

    def test_missing_official_returns_200_without_official_figure(self):
        self._create_rates(omit=("USD_OFFICIAL",))

        response = self._page(cuota=CUOTA, saldo=SALDO)
        html = self._html(response)
        official_rate = self._rate_block(html, "USD_OFFICIAL")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd"), "no disponible")
        self.assertEqual(self._amount(html, "amount_usd_blue"), USD_BLUE_DISPLAY)
        self.assertIn("no disponible", official_rate)
        self.assertNotIn(QUOTE_DATE, official_rate)
        self.assertNotIn("$", official_rate)
        self._assert_rates_region_has_no_date_or_source(html)

    def test_missing_uva_returns_200_without_computed_figures(self):
        self._create_rates(omit=("ARS_UVA",))

        response = self._page(cuota=CUOTA, saldo=SALDO)
        html = self._html(response)
        uva_rate = self._rate_block(html, "ARS_UVA")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._amount(html, "amount_ars"), "no disponible")
        self.assertEqual(self._amount(html, "amount_usd"), "no disponible")
        self.assertEqual(self._amount(html, "amount_usd_blue"), "no disponible")
        self.assertIn("no disponible", uva_rate)
        self.assertNotIn(QUOTE_DATE, uva_rate)
        self.assertNotIn("$", uva_rate)
        self._assert_rates_region_has_no_date_or_source(html)

    def test_zero_official_or_uva_quote_returns_200_without_that_figure(self):
        self._create_rates()
        cases = (
            ("USD_OFFICIAL", 0, "amount_usd"),
            ("USD_OFFICIAL", -2, "amount_usd"),
            ("ARS_UVA", 0, "amount_ars"),
            ("ARS_UVA", -2, "amount_ars"),
        )
        for key, quote, hidden_id in cases:
            with self.subTest(key=key, quote=quote):
                ExchangeRate.objects.filter(key="USD_OFFICIAL").update(last_quote=4)
                ExchangeRate.objects.filter(key="USD_BLUE").update(last_quote=2)
                ExchangeRate.objects.filter(key="ARS_UVA").update(last_quote=2)
                ExchangeRate.objects.filter(key=key).update(last_quote=quote)

                response = self._page(cuota=CUOTA, saldo=SALDO)
                html = self._html(response)
                rate = self._rate_block(html, key)

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                self.assertEqual(self._amount(html, hidden_id), "no disponible")
                self.assertIn("no disponible", rate)
                self.assertNotIn(QUOTE_DATE, rate)
                self.assertNotIn("$", rate)
                self._assert_rates_region_has_no_date_or_source(html)
                if key == "USD_OFFICIAL":
                    self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
                    self.assertEqual(self._amount(html, "amount_usd_blue"), USD_BLUE_DISPLAY)
                else:
                    self.assertEqual(self._amount(html, "amount_usd"), "no disponible")
                    self.assertEqual(self._amount(html, "amount_usd_blue"), "no disponible")

    def test_missing_rate_row_does_not_invent_a_date(self):
        response = self._page(cuota=CUOTA, saldo=SALDO)
        html = self._html(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotRegex(html, r"\d{2}/\d{2}/\d{4}")
        self._assert_rates_region_has_no_date_or_source(html)
        for key in ("ARS_UVA", "USD_OFFICIAL", "USD_BLUE"):
            block = self._rate_block(html, key)
            self.assertIn("no disponible", block)
            self.assertNotIn("$", block)
        self.assertEqual(self._amount(html, "amount_ars"), "no disponible")
        self.assertEqual(self._amount(html, "amount_usd"), "no disponible")
        self.assertEqual(self._amount(html, "amount_usd_blue"), "no disponible")
        self.assertNotIn("$ 1,00", html)
        self.assertNotIn("$ 1.00", html)

    def test_calculator_results_have_no_alert_success(self):
        template = (
            REPO_ROOT / "currencyconverter/templates/currencyconverter/uvaform.html"
        ).read_text(encoding="utf-8")
        stylesheet = (REPO_ROOT / "static/core/css/calculator.css").read_text(encoding="utf-8")
        response = self._page()

        self.assertNotIn("alert-success", template)
        self.assertNotContains(response, "alert-success")
        self.assertEqual(self._html(response).count("calculator-results-card"), 1)
        self.assertIn("var(--surface)", stylesheet)
        self.assertIn("var(--text)", stylesheet)
        self.assertIn("var(--border)", stylesheet)
        self.assertNotIn("#dee2e6", stylesheet)
        self.assertNotIn("#f8f9fa", stylesheet)
        self.assertNotIn("#343a40", stylesheet)

    def test_both_amount_inputs_use_decimal_inputmode(self):
        html = self._html(self._page())
        for element_id in ("id_amount_cuota", "id_amount_deuda"):
            match = re.search(rf'<input\b[^>]*id="{element_id}"[^>]*>', html)
            self.assertIsNotNone(match, element_id)
            self.assertIn('inputmode="decimal"', match.group(0))

    def test_calculator_and_exchange_list_theme_color_metas_are_scoped(self):
        pages = (
            REPO_ROOT / "currencyconverter/templates/currencyconverter/uvaform.html",
            REPO_ROOT / "currencyconverter/templates/currencyconverter/exchangerate_list.html",
        )
        for path in pages:
            template = path.read_text(encoding="utf-8")
            self.assertIn(
                '<meta name="theme-color" content="#343a40" media="(prefers-color-scheme: dark)">',
                template,
            )
            self.assertIn(
                '<meta name="theme-color" content="#f8f9fa" media="(prefers-color-scheme: light)">',
                template,
            )
            self.assertIsNone(UNSCOPED_THEME_COLOR.search(template), path.name)

        calculator = self._html(self._page())
        rates = self._html(self.client.get(reverse("currencyconverter:cotizaciones")))
        self.assertIsNone(UNSCOPED_THEME_COLOR.search(calculator))
        self.assertIsNone(UNSCOPED_THEME_COLOR.search(rates))

    def test_valores_usados_rows_are_single_line_with_nowrap_value(self):
        template = (
            REPO_ROOT / "currencyconverter/templates/currencyconverter/uvaform.html"
        ).read_text(encoding="utf-8")
        stylesheet = (REPO_ROOT / "static/core/css/calculator.css").read_text(
            encoding="utf-8"
        )
        rates_markup = template.split(
            'aria-label="Valores usados para calcular"', 1
        )[1].split("calculator-results-card", 1)[0]
        self.assertNotIn("calculator-rate-date", rates_markup)
        self.assertNotIn("calculator-rate-source", rates_markup)
        self.assertNotIn("Banco Ciudad", rates_markup)
        self.assertNotIn("dolarapi.com", rates_markup)

        self.assertIn(".calculator-page .calculator-rate-value", stylesheet)
        value_rule = stylesheet.split(
            ".calculator-page .calculator-rate-value", 1
        )[1].split("}", 1)[0]
        self.assertIn("white-space: nowrap", value_rule)
        rate_rule = stylesheet.split(".calculator-page .calculator-rate {", 1)[1].split(
            "}", 1
        )[0]
        debt_rule = stylesheet.split(
            ".calculator-page .calculator-debt .calculator-amount {", 1
        )[1].split("}", 1)[0]
        for prop in (
            "display: flex",
            "justify-content: space-between",
            "align-items: baseline",
            "gap: 1rem",
        ):
            self.assertIn(prop, rate_rule)
            self.assertIn(prop, debt_rule)

        when = datetime(2026, 10, 18, 15, 0, tzinfo=dt_timezone.utc)
        self._create_rates(official=1234.56, blue=1500.25, uva=2159.10, when=when)
        response = self._page()
        html = self._html(response)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self._assert_rates_region_has_no_date_or_source(html)
        for key, name, value in (
            ("ARS_UVA", "UVA", "$ 2.159,10"),
            ("USD_OFFICIAL", "USD oficial", "$ 1.234,56"),
            ("USD_BLUE", "USD blue", "$ 1.500,25"),
        ):
            block = self._rate_block(html, key)
            self.assertIn(f'class="calculator-rate-name">{name}</span>', block)
            self.assertEqual(block.count("calculator-rate-name"), 1)
            self.assertEqual(block.count("calculator-rate-value"), 1)
            self.assertIn(value, block)
            self.assertNotIn("calculator-rate-date", block)
            self.assertNotIn("calculator-rate-source", block)
        for presented in (
            response.context["uva_rate"],
            response.context["official_rate"],
            response.context["blue_rate"],
        ):
            self.assertNotIn("date", presented)
            self.assertNotIn("source", presented)
            self.assertIn("value", presented)

    def test_service_worker_cache_is_calculadora_uva_v4(self):
        response = self.client.get("/currencyconverter/service-worker.js")
        script = response.content.decode()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("const CACHE = 'calculadora-uva-v4';", script)
        self.assertNotIn("calculadora-uva-v3", script)

    def test_local_storage_read_write_and_cookie_get_still_works(self):
        script = (
            REPO_ROOT / "static/currencyconverter/js/master.js"
        ).read_text(encoding="utf-8")
        template = (
            REPO_ROOT / "currencyconverter/templates/currencyconverter/uvaform.html"
        ).read_text(encoding="utf-8")
        save_fn = script.split("function saveCalculatorAmounts", 1)[1].split("function ", 1)[0]
        read_fn = script.split("function readCalculatorAmounts", 1)[1].split("function ", 1)[0]

        self.assertIn("localStorage.setItem", save_fn)
        self.assertIn("calculadora_uva_amounts", save_fn)
        self.assertLess(read_fn.find("localStorage.getItem"), read_fn.find('getCookie("_cuota__")'))
        self.assertLess(read_fn.find('getCookie("_cuota__")'), read_fn.find('getCookie("_deuda__")'))
        self.assertIn("saveCalculatorAmounts", template)
        self.assertIn("readCalculatorAmounts", template)
        self.assertIn("?cuota=", template)
        self.assertIn("&saldo=", template)

        self._create_rates()
        self.client.cookies["_cuota__"] = CUOTA
        self.client.cookies["_deuda__"] = SALDO
        response = self._page()
        html = self._html(response)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("cuota=", response.request["QUERY_STRING"])
        self.assertEqual(self._amount(html, "amount_ars"), ARS_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd"), USD_OFFICIAL_DISPLAY)
        self.assertEqual(self._amount(html, "amount_usd_blue"), USD_BLUE_DISPLAY)

from django.contrib.auth import get_user_model

def create_user(**params):
    """Create and return a new user"""
    return get_user_model().objects.create_user(**params)

class PrivateTestViews(TestCase):
    def setUp(self):
        user_details = {
            'name': 'Test Name',
            'email': 'test@example.com',
            'password': 'test-user-password123'
        }
        self.user = create_user(**user_details)
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_get_currency_authenticated(self):
        """ It is supposed that is being tested 
        already by test_get_currencies_no_authentication """
        Currency.objects.create(key='EUR')
        Currency.objects.create(key='ARS')

        url = reverse('currencyconverter:currency-list')

        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        factory = APIRequestFactory()
        request = factory.get('/')

        serializer_context = {
            'request': Request(request),
        }

        currencies = Currency.objects.all().order_by("-key")
        serializer = CurrencySerializer(currencies, many=True, context=serializer_context)
        self.assertEqual(res.data['results'], serializer.data)
        
    def test_post_currency_authenticated(self):
        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        res = self.client.get('/currencyconverter/json/currencies/')
        self.assertEqual(len(res.data), 4)

        factory = APIRequestFactory()
        request = factory.get('/')

        serializer_context = {
            'request': Request(request),
        }

        currencies = Currency.objects.all().order_by('key')
        serializer = CurrencySerializer(currencies, context=serializer_context, many=True)

        self.assertEqual(res.data['results'], serializer.data)

        res = self.client.get(
            '/currencyconverter/json/currencies/EUR/',
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        serializer = CurrencyDetailSerializer(currencies[0], context=serializer_context)
        self.assertEqual(res.data, serializer.data)

    def test_calculadora_uva_authenticated(self):
        res = self.client.get(
            reverse('currencyconverter:calculadora')
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_200_OK)

    def test_put_currency_notallowed(self):
        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        res = self.client.put(
            '/currencyconverter/json/currencies/EUR/',
            {
                'key': 'EUR',
                'description': 'EURO Currency - New description'
            }
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_patch_currency_notallowed(self):
        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        res = self.client.patch(
            '/currencyconverter/json/currencies/EUR/',
            {
                'description': 'EURO Currency - New description'
            }
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_delete_currency_notallowed(self):
        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        res = self.client.delete(
            '/currencyconverter/json/currencies/EUR/'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
    
    def test_duplicate_post_currency_with_same_key_not_allowed(self):
        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        res = self.client.post(
            '/currencyconverter/json/currencies/',
            {
                'key': 'EUR',
                'description': 'EURO Currency'
            }
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_post_exchangerate(self):
        payload_1 = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }

        payload_2 = {
            'key': 'ARS',
            'description': 'EURO Currency'
        }

        currency_1 = Currency.objects.create(**payload_1)
        currency_2 = Currency.objects.create(**payload_2)
        

        payload_3 = {
            'key': 'ARS_EUR',
            'numerator': currency_1.key,
            'denominator': currency_2.key
        }

        res = self.client.post('/currencyconverter/json/exchangerates/',
            payload_3,
            format='json'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

    def test_patch_exchangerate_notallowed(self):
        payload_1 = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }

        payload_2 = {
            'key': 'ARS',
            'description': 'ARS Currency'
        }

        currency_1 = Currency.objects.create(**payload_1)
        currency_2 = Currency.objects.create(**payload_2)

        payload_3 = {
            'key': 'ARS_EUR',
            'numerator': currency_1,
            'denominator': currency_2
        }

        exchange_rate = ExchangeRate.objects.create(**payload_3)

        res = self.client.patch('/currencyconverter/json/exchangerates/' + 
                                exchange_rate.key + '/',
            {'numerator': currency_2.key},
            format='json'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
    
    def test_put_exchangerate_notallowed(self):
        payload_1 = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }

        payload_2 = {
            'key': 'ARS',
            'description': 'ARS Currency'
        }

        currency_1 = Currency.objects.create(**payload_1)
        currency_2 = Currency.objects.create(**payload_2)

        payload_3 = {
            'key': 'ARS_EUR',
            'numerator': currency_1,
            'denominator': currency_2
        }

        exchange_rate = ExchangeRate.objects.create(**payload_3)

        res = self.client.put('/currencyconverter/json/exchangerates/' + 
                                exchange_rate.key + '/',
            {'numerator': currency_2.key},
            format='json'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_delete_exchangerate_notallowed(self):
        payload_1 = {
            'key': 'EUR',
            'description': 'EURO Currency'
        }

        payload_2 = {
            'key': 'ARS',
            'description': 'ARS Currency'
        }

        currency_1 = Currency.objects.create(**payload_1)
        currency_2 = Currency.objects.create(**payload_2)

        payload_3 = {
            'key': 'ARS_EUR',
            'numerator': currency_1,
            'denominator': currency_2
        }

        exchange_rate = ExchangeRate.objects.create(**payload_3)

        res = self.client.delete('/currencyconverter/json/exchangerates/' + 
                                exchange_rate.key + '/'
        )

        self.assertNotEqual(res.reason_phrase, 'Not Found')
        self.assertEqual(res.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_exchangerate_last_quote_zero(self):
        currency = Currency.objects.create(key='USD')
        rate = ExchangeRate.objects.create(
            key='RATE',
            numerator=currency,
            denominator=currency,
            last_quote=0.0
        )
        self.assertEqual(rate.last_quote, 0.0)
