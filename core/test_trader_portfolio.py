from unittest.mock import MagicMock, patch

from django.db import DatabaseError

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

    @patch("core.trader.current", return_value=None)
    @patch("core.trader_portfolio.read")
    @patch("core.trader.recent_operations")
    def test_staff_activity_uses_confirmed_slots_and_actual_sell_evidence(self, recent, read, current):
        read.return_value = {
            "status": "DEGRADED", "accounting": {"status": "VERIFIED"},
            "operational": {"status": "PARTIAL", "sell_evidence": {
                "status": "FRESH", "journal_tip_current": True,
                "evaluated_at": "2026-12-31T12:00:00Z", "detail": [
                    {"asset": "ETH", "symbol": "ETHUSDT", "scope": "TRADING", "quantity": "1",
                     "fresh": True, "decision": "NO_EXIT_SIGNAL", "outcome": "NO_EXIT_SIGNAL"},
                ],
            }},
            "buy_eligibility": {"capacity_occupying_symbols": {
                "confirmed": ["ETHUSDT", "SOLUSDT", "BNBUSDT"], "with_unknown_reserved": ["ETHUSDT", "SOLUSDT", "BNBUSDT", "OPUSDT"],
            }},
            "holdings": {"positive_asset_count": 2, "detail": [
                {"asset": "ETH", "symbol": "ETHUSDT", "classification": "MATERIAL",
                 "scopes": {"TRADING": {"quantity": "1", "cost_basis_usdt": "100", "value_usdt": "102.5"}}},
                {"asset": "BNB", "symbol": "BNBUSDT", "classification": "MATERIAL",
                 "scopes": {"HOLD": {"quantity": "2", "cost_basis_usdt": "100", "value_usdt": "110"}}},
            ]},
        }
        recent.return_value = ([
            ("SellRequest", "protective-owner", "OPUSDT", "stop_loss_reached",
             "2026-12-31T13:00:00Z", "9.70", "10.0", "-0.31", "KNOWN", "KNOWN", "FULL"),
            ("BuyRequest", "grok-bot", "ZENUSDT", "momentum",
             "2026-12-31T12:00:00Z", "10", "10", None, "KNOWN", "KNOWN", "FULL"),
            ("BuyRequest", "runtime-threshold", "DOTUSDT", "signal",
             "2026-12-31T11:00:00Z", "10", "10", None, "KNOWN", "KNOWN", "FULL"),
            ("SellRequest", "runtime-threshold", "LINKUSDT", "take_profit_reached",
             "2026-12-31T10:00:00Z", "10.5", "10", "0.5", "KNOWN", "KNOWN", "PARTIAL"),
            ("SellRequest", "external", "OTHERUSDT", "discretionary",
             "2026-12-31T09:00:00Z", "10", None, None, "UNKNOWN", "KNOWN", "FULL"),
        ], True)
        self.client.force_login(operator())
        page = self.client.get(PAGE)
        self.assertContains(page, "Posiciones actuales")
        self.assertContains(page, "+2,50%")
        self.assertContains(page, "Monitoreando SL/TP")
        self.assertContains(page, "SOLUSDT")
        self.assertContains(page, "OPUSDT")
        self.assertContains(page, "alcance no verificado")
        self.assertContains(page, "originalmente liquidado")
        self.assertContains(page, "Ejecución parcial")
        self.assertContains(page, "momentum")
        self.assertContains(page, "Historial parcial")
        self.assertContains(page, "Últimas operaciones")

        for line in ("SELL · Stop Loss", "-3,10%", "BUY · grok-bot", "BUY · Bot interno",
                     "SELL · Take Profit", "+5,00%", "Sin PnL", "31/12 10:00 ART"):
            self.assertContains(page, line)
        self.assertEqual(len(page.context["current_positions"]), 3)
        self.assertNotIn("BNB", [r["asset"] for r in page.context["current_positions"]])
        self.assertIn("no-store", page.headers["Cache-Control"])
        recent.reset_mock()
        read.return_value = {"status": "AVAILABLE", "publication": None}
        response = self.get_portfolio()
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"grok-bot", response.content)
        recent.assert_not_called()

    @patch("core.trader.current", return_value=None)
    @patch("core.trader.recent_operations", return_value=([], False))
    @patch("core.trader_portfolio.read")
    def test_current_positions_distinguishes_truncated_unknown_capacity_from_verified_empty(self, read, recent, current):
        hold = {"asset": "BNB", "symbol": "BNBUSDT",
                "scopes": {"HOLD": {"quantity": "1", "cost_basis_usdt": "100"}}}
        trading = {"asset": "ETH", "symbol": "ETHUSDT",
                   "scopes": {"TRADING": {"quantity": "0.1", "cost_basis_usdt": "100"}}}
        self.client.force_login(operator())
        for count, rows, omitted, incomplete in (
            (1, [hold], 1, True),
            (2, [hold, trading], 1, True),
            (None, [hold], 0, True),
            (0, [hold], 1, False),
            (1, [hold, trading], 1, False),
        ):
            with self.subTest(count=count, omitted=omitted, incomplete=incomplete):
                holdings = {"positive_asset_count": len(rows) + omitted,
                            "detail": rows, "detail_omitted_count": omitted}
                if count is not None:
                    holdings["trading_asset_count"] = count
                read.return_value = {
                    "status": "DEGRADED", "accounting": {"status": "VERIFIED"},
                    "buy_eligibility": None, "holdings": holdings,
                }
                page = self.client.get(PAGE)
                self.assertNotContains(page, "Sin posiciones que ocupen cupo.")
                if incomplete:
                    self.assertContains(page, "Cobertura de posiciones TRADING incompleta.")
                    self.assertNotContains(page, "Sin posiciones TRADING registradas.")
                else:
                    self.assertNotContains(page, "Cobertura de posiciones TRADING incompleta.")
                    if count == 0:
                        self.assertContains(page, "Sin posiciones TRADING registradas.")
                if trading in rows:
                    self.assertContains(page, "Cupo sin verificar")
                    self.assertEqual(len(page.context["current_positions"]), 1)

        # A verified empty canonical capacity list can still report zero slots.
        read.return_value["buy_eligibility"] = {
            "capacity_occupying_symbols": {"confirmed": [], "with_unknown_reserved": []},
        }
        page = self.client.get(PAGE)
        self.assertContains(page, "Sin posiciones que ocupen cupo.")
        self.assertNotContains(page, "Cobertura de posiciones TRADING incompleta.")

    @patch("core.trader.current", return_value=None)
    @patch("core.trader.recent_operations", side_effect=DatabaseError("journal timeout"))
    @patch("core.trader_portfolio.read", return_value={"status": "UNAVAILABLE"})
    def test_optional_history_failure_does_not_break_manual_page(self, read, history, current):
        self.client.force_login(operator())
        page = self.client.get(PAGE)
        self.assertContains(page, "Historial no disponible.")
        self.assertContains(page, "Enviar solicitud BUY")

    def test_sell_evidence_fails_closed_and_selected_trade_can_clear_trigger(self):
        from core.trader_activity import current_positions

        row = dict(asset="ETH", symbol="ETHUSDT", scope="TRADING", quantity="1", fresh=True,
                   decision="TAKE_PROFIT", outcome="NO_EXIT_SIGNAL", selected_decision="NO_EXIT_SIGNAL", selected_fresh=True)
        evidence = dict(status="FRESH", journal_tip_current=False, detail=[row])
        scope = dict(quantity="1", value_usdt="105", cost_basis_usdt="100")
        portfolio = dict(accounting={"status": "VERIFIED"},
                         buy_eligibility={"capacity_occupying_symbols": {
                             "confirmed": ["ETHUSDT"], "with_unknown_reserved": ["ETHUSDT"]}},
                         operational={"status": "FRESH", "sell_evidence": evidence},
                         holdings={"detail": [{"asset": "ETH", "symbol": "ETHUSDT",
                                               "scopes": {"TRADING": scope}}]})
        position, = current_positions(portfolio)
        self.assertEqual(position["status"], "Monitoreando SL/TP")
        self.assertTrue(position["historical"])
        row.update(outcome="PUBLISHED", selected_decision="TAKE_PROFIT", selected_fresh=False)
        self.assertEqual(current_positions(portfolio)[0]["status"], "SL/TP sin evidencia vigente")
        row["selected_fresh"] = True
        position, = current_positions(portfolio)
        self.assertEqual(position["status"], "TP publicado · ejecución sin confirmar")
        row.update(outcome="NO_TRADEABLE_EXIT", precheck="min_notional",
                   fallback={"planned_to_sell": "1", "precheck": "max_quantity"}, blocker="max_quantity")
        self.assertEqual(current_positions(portfolio)[0]["status"], "TP no ejecutable")
        row["fallback"]["precheck"] = "min_notional"
        row["blocker"] = "min_notional"
        self.assertEqual(current_positions(portfolio)[0]["status"], "TP bloqueado · mínimo Binance")
        row["fresh"] = False
        position, = current_positions(portfolio)
        self.assertEqual(position["status"], "SL/TP sin evidencia vigente")
        self.assertFalse(position["historical"])
        row["fresh"] = True
        row["quantity"] = "2"
        self.assertEqual(current_positions(portfolio)[0]["status"], "SL/TP sin evidencia vigente")
        row["quantity"] = "1"
        evidence["status"] = "STALE"
        portfolio["operational"]["status"] = "STALE"
        self.assertIsNone(current_positions(portfolio)[0]["percent"])
        self.assertEqual(current_positions(portfolio)[0]["status"], "SL/TP sin evidencia vigente")
        portfolio["operational"]["status"] = "PARTIAL"
        scope["cost_basis_usdt"] = None
        self.assertIsNone(current_positions(portfolio)[0]["percent"])
        portfolio["accounting"]["status"] = "STALE"
        self.assertIsNone(current_positions(portfolio))

    @patch("core.trader._journal")
    def test_history_query_is_bounded_and_scoped_to_bound_account(self, journal):
        from core import trader
        from core.test_trader import STREAM

        cursor = MagicMock()
        journal.return_value.cursor.return_value.__enter__.return_value = cursor
        cursor.fetchall.return_value = [(None,) * 11 + (False,)]
        self.assertEqual(trader.recent_operations(), ([], False))
        sql, parameters = cursor.execute.call_args.args
        self.assertEqual(parameters, [STREAM, "fixture"])
        self.assertIn("WHERE stream_id=%s", sql)
        self.assertIn("account_ref=%s", sql)
        self.assertIn("MATERIALIZED", sql)
        self.assertIn("LIMIT 512", sql)
        self.assertIn("payload->>'status'='SUCCESS'", sql)
        self.assertIn("ORDER BY seq DESC LIMIT 10", sql)
        self.assertTrue(sql.strip().startswith("WITH"))
        self.assertEqual(cursor.execute.call_count, 1)
