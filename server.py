"""Solana Quant & Arbitrage Terminal - Backend server powered by CoinGecko Pro API & Solana RPC."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from quant_engine import (
    analyze_pool_arbitrage,
    compute_portfolio_concentration,
    compute_risk_metrics,
    safe_float,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SOLANA_RPC_URL = "https://api.mainnet-beta.solana.com"
WSOL_MINT = "So11111111111111111111111111111111111111112"

BENCHMARK_TOKENS = [
    {"symbol": "SOL", "name": "Wrapped SOL", "address": WSOL_MINT},
    {"symbol": "JUP", "name": "Jupiter", "address": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN"},
    {"symbol": "BONK", "name": "Bonk", "address": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263"},
    {"symbol": "RAY", "name": "Raydium", "address": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R"},
    {"symbol": "PYTH", "name": "Pyth Network", "address": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3"},
]


def load_env_file() -> None:
    """Load key=value pairs from .env if present."""
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip())


def cg_headers_and_bases() -> tuple[str, str, dict[str, str]]:
    """Return (core_base, onchain_base, headers) using CoinGecko API key or public fallback."""
    api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    tier = os.environ.get("COINGECKO_API_TIER", "pro").strip().lower()
    headers = {"Accept": "application/json", "User-Agent": "SolanaQuantTerminal/1.0"}
    if api_key and tier == "pro":
        headers["x-cg-pro-api-key"] = api_key
        return "https://pro-api.coingecko.com/api/v3", "https://pro-api.coingecko.com/api/v3/onchain", headers
    if api_key:
        headers["x-cg-demo-api-key"] = api_key
        return "https://api.coingecko.com/api/v3", "https://api.coingecko.com/api/v3/onchain", headers
    return "https://api.coingecko.com/api/v3", "https://api.geckoterminal.com/api/v2", headers


def fetch_json(url: str, headers: dict[str, str] | None = None, payload: dict | None = None) -> Any:
    """Perform HTTP GET or POST JSON request."""
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req_headers = dict(headers or {})
    if payload is not None:
        req_headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST" if payload else "GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_quant_analysis(address: str, timeframe: str = "hour", trade_usd: float = 1000.0) -> dict[str, Any]:
    """Fetch token, pools, and OHLCV from CoinGecko and compute quant/arbitrage metrics."""
    _, onchain_base, headers = cg_headers_and_bases()
    addr = urllib.parse.quote(address.strip(), safe="")
    tf = timeframe if timeframe in ("day", "hour", "minute") else "hour"

    token_resp = fetch_json(f"{onchain_base}/networks/solana/tokens/{addr}", headers=headers)
    token_attrs = (token_resp.get("data") or {}).get("attributes") or {}

    pools_resp = fetch_json(f"{onchain_base}/networks/solana/tokens/{addr}/pools", headers=headers)
    pools = pools_resp.get("data") or []

    candles: list[dict[str, float]] = []
    top_pool_addr = ((pools[0].get("attributes") or {}).get("address")) if pools else None
    if top_pool_addr:
        agg = "15" if tf == "minute" else "1"
        ohlcv_url = (
            f"{onchain_base}/networks/solana/pools/{urllib.parse.quote(top_pool_addr, safe='')}"
            f"/ohlcv/{tf}?aggregate={agg}&limit=60"
        )
        try:
            ohlcv_resp = fetch_json(ohlcv_url, headers=headers)
            raw_list = (((ohlcv_resp.get("data") or {}).get("attributes") or {}).get("ohlcv_list")) or []
            for row in reversed(raw_list):
                if len(row) >= 6:
                    candles.append({
                        "ts": int(row[0]),
                        "open": safe_float(row[1]),
                        "high": safe_float(row[2]),
                        "low": safe_float(row[3]),
                        "close": safe_float(row[4]),
                        "volume": safe_float(row[5]),
                    })
        except Exception:
            pass

    price_usd = safe_float(token_attrs.get("price_usd"))
    risk = compute_risk_metrics(candles, timeframe=tf)
    pool_analysis = analyze_pool_arbitrage(pools, trade_usd=trade_usd, spot_price=price_usd)
    fdv_usd = safe_float(token_attrs.get("fdv_usd"))
    mc_usd = safe_float(token_attrs.get("market_cap_usd"))
    reserve_usd = safe_float(token_attrs.get("total_reserve_in_usd"))
    vol_24h = safe_float((token_attrs.get("volume_usd") or {}).get("h24"))

    return {
        "address": token_attrs.get("address") or address,
        "name": token_attrs.get("name") or "Unknown Token",
        "symbol": token_attrs.get("symbol") or "???",
        "image_url": token_attrs.get("image_url"),
        "timeframe": tf,
        "trade_usd": trade_usd,
        "market": {
            "price_usd": price_usd,
            "market_cap_usd": mc_usd,
            "fdv_usd": fdv_usd,
            "reserve_usd": reserve_usd,
            "volume_24h_usd": vol_24h,
            "turnover_ratio": round((vol_24h / reserve_usd), 2) if reserve_usd > 0 else 0.0,
        },
        "risk": risk,
        "candles": candles,
        "arbitrage": pool_analysis["arbitrage"],
        "order_flow": pool_analysis["order_flow"],
        "pools": pool_analysis["pools"][:10],
    }


def get_trending_pools() -> list[dict[str, Any]]:
    """Fetch trending Solana DEX pools with turnover metrics."""
    _, onchain_base, headers = cg_headers_and_bases()
    resp = fetch_json(f"{onchain_base}/networks/solana/trending_pools", headers=headers)
    out = []
    for p in (resp.get("data") or [])[:10]:
        attrs = p.get("attributes") or {}
        rels = p.get("relationships") or {}
        base_id = ((rels.get("base_token") or {}).get("data") or {}).get("id", "")
        token_addr = base_id.replace("solana_", "") if base_id.startswith("solana_") else ""
        if not token_addr:
            continue
        res = safe_float(attrs.get("reserve_in_usd"))
        vol = safe_float((attrs.get("volume_usd") or {}).get("h24"))
        out.append({
            "pool_name": attrs.get("name"),
            "token_address": token_addr,
            "price_usd": safe_float(attrs.get("base_token_price_usd")),
            "price_change_24h": safe_float((attrs.get("price_change_percentage") or {}).get("h24")),
            "reserve_usd": res,
            "volume_24h_usd": vol,
            "turnover": round((vol / res), 2) if res > 0 else 0.0,
        })
    return out


def get_portfolio_risk(pubkey: str) -> dict[str, Any]:
    """Fetch Solana wallet holdings via RPC and price them live with CoinGecko multi-token endpoint."""
    bal_resp = fetch_json(SOLANA_RPC_URL, payload={"jsonrpc": "2.0", "id": 1, "method": "getBalance", "params": [pubkey]})
    sol_bal = (((bal_resp.get("result") or {}).get("value")) or 0) / 1_000_000_000

    tok_resp = fetch_json(SOLANA_RPC_URL, payload={
        "jsonrpc": "2.0",
        "id": 2,
        "method": "getTokenAccountsByOwner",
        "params": [pubkey, {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"}, {"encoding": "jsonParsed"}],
    })

    raw_holdings = [{"mint": WSOL_MINT, "amount": sol_bal, "symbol_hint": "SOL"}]
    for acc in (tok_resp.get("result") or {}).get("value") or []:
        info = (((acc.get("account") or {}).get("data") or {}).get("parsed") or {}).get("info") or {}
        amt = safe_float((info.get("tokenAmount") or {}).get("uiAmount"))
        mint = info.get("mint")
        if amt > 0 and mint:
            raw_holdings.append({"mint": mint, "amount": amt})

    raw_holdings = raw_holdings[:25]
    mints = ",".join(urllib.parse.quote(h["mint"], safe="") for h in raw_holdings)
    _, onchain_base, headers = cg_headers_and_bases()

    token_meta: dict[str, dict[str, Any]] = {}
    try:
        multi_resp = fetch_json(f"{onchain_base}/networks/solana/tokens/multi/{mints}", headers=headers)
        for item in multi_resp.get("data") or []:
            attrs = item.get("attributes") or {}
            addr = attrs.get("address")
            if addr:
                token_meta[addr] = {
                    "symbol": attrs.get("symbol") or addr[:5],
                    "name": attrs.get("name") or addr[:8],
                    "price_usd": safe_float(attrs.get("price_usd")),
                }
    except Exception:
        pass

    priced = []
    for h in raw_holdings:
        meta = token_meta.get(h["mint"], {})
        price = safe_float(meta.get("price_usd"))
        usd_val = h["amount"] * price
        priced.append({
            "mint": h["mint"],
            "symbol": meta.get("symbol") or h.get("symbol_hint") or h["mint"][:5],
            "name": meta.get("name") or "SPL Token",
            "amount": round(h["amount"], 4),
            "price_usd": price,
            "usd_value": round(usd_val, 2),
        })

    summary = compute_portfolio_concentration(priced)
    return {"pubkey": pubkey, "sol_balance": round(sol_bal, 4), **summary}


def search_tokens(query: str) -> list[dict[str, Any]]:
    """Search CoinGecko for tokens."""
    core_base, _, headers = cg_headers_and_bases()
    resp = fetch_json(f"{core_base}/search?query={urllib.parse.quote(query.strip())}", headers=headers)
    return [
        {
            "id": c.get("id"),
            "name": c.get("name"),
            "symbol": c.get("symbol"),
            "rank": c.get("market_cap_rank"),
        }
        for c in (resp.get("coins") or [])[:8]
    ]


def resolve_coin_to_solana(coin_id: str) -> str | None:
    """Resolve CoinGecko coin ID to Solana mint address."""
    if coin_id == "solana":
        return WSOL_MINT
    core_base, _, headers = cg_headers_and_bases()
    resp = fetch_json(
        f"{core_base}/coins/{urllib.parse.quote(coin_id, safe='')}?localization=false&tickers=false&market_data=false&community_data=false&developer_data=false",
        headers=headers,
    )
    return (resp.get("platforms") or {}).get("solana")


class QuantHandler(SimpleHTTPRequestHandler):
    """HTTP request handler for Solana Quant Terminal."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def send_json(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        try:
            if parsed.path == "/api/health":
                self.send_json(HTTPStatus.OK, {"status": "ok"})
                return
            if parsed.path == "/api/benchmarks":
                self.send_json(HTTPStatus.OK, {"tokens": BENCHMARK_TOKENS})
                return
            if parsed.path == "/api/trending":
                self.send_json(HTTPStatus.OK, {"pools": get_trending_pools()})
                return
            if parsed.path == "/api/analyze":
                address = (params.get("address") or [""])[0].strip()
                tf = (params.get("tf") or ["hour"])[0].strip()
                trade_usd = safe_float((params.get("trade_usd") or ["1000"])[0], 1000.0)
                if not address:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing address"})
                    return
                self.send_json(HTTPStatus.OK, get_quant_analysis(address, tf, trade_usd))
                return
            if parsed.path == "/api/portfolio":
                pubkey = (params.get("pubkey") or [""])[0].strip()
                if not pubkey:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing pubkey"})
                    return
                self.send_json(HTTPStatus.OK, get_portfolio_risk(pubkey))
                return
            if parsed.path == "/api/search":
                q = (params.get("q") or [""])[0].strip()
                self.send_json(HTTPStatus.OK, {"results": search_tokens(q) if q else []})
                return
            if parsed.path == "/api/resolve":
                cid = (params.get("id") or [""])[0].strip()
                if not cid:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Missing id"})
                    return
                self.send_json(HTTPStatus.OK, {"coin_id": cid, "solana_address": resolve_coin_to_solana(cid)})
                return
        except urllib.error.HTTPError as exc:
            self.send_json(exc.code, {"error": f"Upstream API error ({exc.code})"})
            return
        except Exception as exc:
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()


def main() -> None:
    load_env_file()
    port = int(os.environ.get("PORT", "8790"))
    server = ThreadingHTTPServer(("127.0.0.1", port), QuantHandler)
    print(f"Solana Quant Terminal running at http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
