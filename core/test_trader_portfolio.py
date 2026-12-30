from unittest.mock import patch

from django.template import Context, Template
from django.test import Client, TestCase, override_settings

from core.test_trader import AGENT_TOKEN, AGENTS, PAGE, SUBMIT, TARGET, agent_tokens, operator


PORTFOLIO = "/api/traders/portfolio/"


@TARGET
@AGENTS
class TraderPortfolioViews(TestCase):
    def get_portfolio(self, token=AGENT_TOKEN, client=None):
        return (client or Client()).get(PORTFOLIO, headers={"Authorization": f"Bearer {token}"})

    def test_authenticated_portfolio_is_explicitly_unavailable_when_disabled(self):
        response = self.get_portfolio()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["reason"], "portfolio_disabled")
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_requires_bound_bearer_even_with_staff_session(self):
        self.client.force_login(operator())
        self.assertEqual(self.client.get(PORTFOLIO).status_code, 401)
        self.assertEqual(self.get_portfolio("invalid", self.client).status_code, 401)
        for config in (agent_tokens(account="wrong", alpha=[AGENT_TOKEN]),
                       agent_tokens(stream="ba58b5d6-88ea-4151-b237-02549c9d9816", alpha=[AGENT_TOKEN])):
            with override_settings(TRADER_API_TOKEN_DIGESTS=config):
                self.assertEqual(self.get_portfolio().status_code, 401)
        self.assertEqual(self.get_portfolio(client=self.client).status_code, 503)
        forbidden = self.client.post(PORTFOLIO, headers={"Authorization": f"Bearer {AGENT_TOKEN}"})
        self.assertEqual(forbidden.status_code, 405)

    @patch("core.trader._publish")
    @patch("core.trader.current", return_value=None)
    def test_staff_sell_requires_confirmation_and_uses_trading_scope(self, current, publish):
        owner = operator()
        self.client.force_login(owner)
        operation = self.client.get(PAGE).context["request_id"]
        data = dict(request_id=operation, operation="SELL", symbol="ETHUSDT",
                    base_quantity="0.125", inventory_scope="HOLD")
        self.assertEqual(self.client.post(SUBMIT, data).status_code, 400)
        self.assertEqual(self.client.post(SUBMIT, data | {"confirm": "yes"}).status_code, 400)
        publish.assert_not_called()
        publish.return_value = {"status": "PENDING"}
        self.assertEqual(self.client.post(SUBMIT, data | {"confirm": "yes", "inventory_scope": "TRADING"}).status_code, 202)
        publish.assert_called_once_with(owner.pk, operation, {
            "symbol": "ETHUSDT", "planned_to_sell": "0.125",
        })

    @patch("core.trader.current", return_value=None)
    @patch("core.trader_portfolio.read")
    def test_mobile_portfolio_formats_es_ar_and_keeps_exact_form_decimal(self, read, current):
        scope = dict(quantity="1234.125000000001", cost_basis_usdt="150.125",
                     value_usdt="200.000", market_value_minus_cost_usdt="49.875")
        read.return_value = {
            "status": "AVAILABLE",
            "capital": dict(journal_usdt="12345.875", journal_usdt_net_commitments="12000.000",
                            unresolved_usdt_commitments="345.875"),
            "holdings": {"positive_asset_count": 1, "detail": [
                dict(asset="ETH", symbol="ETHUSDT", classification="MATERIAL", journal_quantity=scope["quantity"],
                     scopes={"TRADING": scope}),
            ]},
        }
        self.client.force_login(operator())
        page = self.client.get(PAGE, HTTP_ACCEPT_LANGUAGE="es-AR")
        for text in ("12.345,875", "12.000,00", "200,00 USDT", "49,875 USDT", "1.234,125000000001 ETH",
                     'max="1234.125000000001"'):
            self.assertContains(page, text)
        self.assertNotContains(page, "200.000 USDT")

    @patch("core.trader.current", return_value=None)
    @patch("core.trader_portfolio.read")
    def test_mobile_portfolio_distinguishes_range_exact_zero_and_unavailable(self, read, current):
        self.client.force_login(operator())
        for eligibility, slots, uncertainty in (
            (dict(max_positions=4, free_position_slots=dict(exact=None, lower=2, upper=3),
                  effective_occupied_positions=dict(exact=None, lower=1, upper=2),
                  unknown_valuation_capacity_count=1), "2–3 de 4", True),
            (dict(max_positions=4, free_position_slots=dict(exact=0, lower=0, upper=0),
                  effective_occupied_positions=dict(exact=4, lower=4, upper=4),
                  unknown_valuation_capacity_count=0), "0 de 4", False),
            (None, "Sin datos", False),
        ):
            with self.subTest(slots=slots):
                read.return_value = {
                    "status": "AVAILABLE",
                    "capital": dict(journal_usdt="100", journal_usdt_net_commitments="100",
                                    unresolved_usdt_commitments="0"),
                    "buy_eligibility": eligibility,
                }
                page = self.client.get(PAGE)
                self.assertContains(page, f"<dt>Cupos libres TRADING</dt><dd>{slots}</dd>", html=True)
                if uncertainty:
                    self.assertContains(page, "Cupos TRADING confirmados · 1")
                    self.assertContains(page, "Activos TRADING con cupo incierto · 1")
                else:
                    self.assertNotContains(page, "Activos TRADING con cupo incierto")

    def test_percent_display_uses_exact_es_ar_decimal(self):
        template = Template("{% load trader_numbers %}{{ percent|es_ar_decimal:2 }}%")
        self.assertEqual(template.render(Context({"percent": "-1234.125"})), "-1.234,125%")
