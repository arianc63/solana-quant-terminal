# Solana Quant & Arbitrage Terminal

A quantitative trading, DEX arbitrage, and portfolio risk terminal for Solana, powered by **CoinGecko Pro API** and **Solana Mainnet RPC**.

Built for the **Long Tail: Trading & Financial Markets with CoinGecko Data** hackathon track on Superteam Earn.

## Key Capabilities
- **Multi-Timeframe OHLCV Candlestick Engine (`15m` / `1h` / `1d`):** Interactive HTML5 Canvas candlestick + volume chart with hover crosshair, **EMA(9)**, **EMA(21)**, and toggleable **Bollinger Bands (20, 2σ)**.
- **Quantitative Risk Metrics:** Real-time **RSI(14)**, **Annualized Volatility (%)**, **Max Drawdown (%)**, **95% Historical Bar VaR**, **20-Bar Support/Resistance**, and **24h Vol/Liquidity Turnover**.
- **EMA(9/21) Strategy Backtester:** Live backtest on the fetched 60-candle series comparing Strategy Return vs. Buy-and-Hold, signal count, and win rate.
- **Cross-Pool Arbitrage & Execution Matrix:** Compares Solana DEX pools (Raydium, Orca, Meteora, etc.), calculates gross price spread, estimates two-leg AMM slippage for any USD trade size, and computes **Net Arbitrage Edge (%)** after DEX fees.
- **24h DEX Order-Flow Imbalance:** Aggregates buy vs. sell transaction counts across Solana pools.
- **Solana Portfolio Valuation & Concentration Risk (HHI):** Connects Phantom/Solflare (or loads Demo Portfolio) via Solana Mainnet RPC, batches token pricing through CoinGecko's `/tokens/multi/{addresses}` endpoint, and computes **Herfindahl-Hirschman Index (HHI)** concentration risk.
- **CSV Data Export:** Export raw OHLCV candle data for external quant modeling.

## Quick Start

1. **Configure API Key (optional for development, recommended for Pro limits):**
   ```bash
   cp .env.example .env
   ```
   Set `COINGECKO_API_KEY` and `COINGECKO_API_TIER=pro` (or `demo`).

2. **Run the terminal:**
   ```bash
   python server.py
   ```
   Open `http://127.0.0.1:8790` in your browser.

3. **Run unit tests:**
   ```bash
   python -m unittest test_quant.py -v
   ```
