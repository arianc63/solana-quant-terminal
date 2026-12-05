import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from quant_engine import (
    analyze_pool_arbitrage,
    compute_portfolio_concentration,
    compute_risk_metrics,
    estimate_amm_slippage_pct,
)
from server import QuantHandler


class TestQuantEngine(unittest.TestCase):
    def test_risk_metrics_and_backtest(self) -> None:
        candles = [
            {"ts": i, "open": 10 + i * 0.2, "high": 10.5 + i * 0.2, "low": 9.8 + i * 0.2, "close": 10 + i * 0.2, "volume": 1000}
            for i in range(40)
        ]
        res = compute_risk_metrics(candles, timeframe="hour")
        self.assertIsNotNone(res["rsi_14"])
        self.assertGreater(res["rsi_14"], 50.0)
        self.assertIn("backtest", res)
        self.assertGreater(res["resistance_usd"], res["support_usd"])

    def test_cross_pool_arbitrage(self) -> None:
        pools = [
            {
                "attributes": {
                    "name": "SOL/USDC Raydium",
                    "address": "pool1",
                    "base_token_price_usd": "100.00",
                    "reserve_in_usd": "2000000",
                    "volume_usd": {"h24": "5000000"},
                    "transactions": {"h24": {"buys": 600, "sells": 400}},
                },
                "relationships": {"dex": {"data": {"id": "raydium"}}},
            },
            {
                "attributes": {
                    "name": "SOL/USDC Orca",
                    "address": "pool2",
                    "base_token_price_usd": "101.50",
                    "reserve_in_usd": "1500000",
                    "volume_usd": {"h24": "3000000"},
                    "transactions": {"h24": {"buys": 300, "sells": 200}},
                },
                "relationships": {"dex": {"data": {"id": "orca"}}},
            },
        ]
        arb = analyze_pool_arbitrage(pools, trade_usd=1000.0)
        self.assertTrue(arb["arbitrage"]["has_opportunity"])
        self.assertEqual(arb["arbitrage"]["gross_spread_pct"], 1.5)
        self.assertGreater(arb["order_flow"]["buy_pressure_pct"], 55.0)

    def test_portfolio_concentration_hhi(self) -> None:
        holdings = [
            {"mint": "a", "symbol": "SOL", "usd_value": 900.0},
            {"mint": "b", "symbol": "JUP", "usd_value": 100.0},
        ]
        res = compute_portfolio_concentration(holdings)
        self.assertEqual(res["total_usd"], 1000.0)
        self.assertEqual(res["hhi"], 8200.0)
        self.assertEqual(res["concentration_label"], "High Concentration Risk")

    def test_amm_slippage_bounds(self) -> None:
        self.assertLess(estimate_amm_slippage_pct(1000, 2_000_000), 0.2)
        self.assertGreater(estimate_amm_slippage_pct(50_000, 100_000), 40.0)

    def test_http_endpoints(self) -> None:
        srv = ThreadingHTTPServer(("127.0.0.1", 0), QuantHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(json.loads(r.read().decode())["status"], "ok")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/benchmarks", timeout=5) as r:
                self.assertEqual(r.status, 200)
                self.assertGreaterEqual(len(json.loads(r.read().decode())["tokens"]), 5)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
