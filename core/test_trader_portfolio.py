from unittest.mock import patch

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
