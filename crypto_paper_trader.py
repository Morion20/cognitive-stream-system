"""
Multi-Strategy Crypto Paper Trading Engine for Bitcoin
=======================================================
Uses live Binance public API (no key needed for ticker data).
3 strategies: Trend-Following (SMA crossover), Mean-Reversion (Bollinger Bands), Momentum (RSI).
Risk management: position sizing, stop-loss, take-profit.
Tracks all trades in CSV. Outputs performance summary.

Architecture:
  - BaseStrategy (with predict())
  - TrendFollowing, MeanReversion, Momentum (inherit BaseStrategy)
  - RegimeClassifier (detects market regime)
  - Orchestrator (coordinates strategies)
  - PaperTrader (executes simulated trades)
  - Reporter (generates summary + CSV)
"""

import json
import math
import os
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.request import Request, urlopen

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CONFIG = {
    "symbol": "BTCUSDT",
    "interval": "1h",  # 1h, 4h, 1d
    "lookback_bars": 200,  # how many candles to fetch for indicators
    "regime_vol_threshold": 40,  # percentile for high-vol regime
    "sma_fast": 20,
    "sma_slow": 200,
    "bb_period": 20,
    "bb_std": 2.0,
    "rsi_period": 14,
    "rsi_overbought": 70,
    "rsi_oversold": 30,
    "risk_per_trade": 0.02,  # 2% of capital per trade
    "stop_loss_pct": 0.05,  # 5% stop-loss
    "take_profit_pct": 0.10,  # 10% take-profit
    "initial_capital": 10000.0,
    "csv_path": "paper_trades.csv",
}

# ---------------------------------------------------------------------------
# Binance API client (public, no auth needed)
# ---------------------------------------------------------------------------


class BinanceClient:
    """Fetches kline/candlestick data from Binance public API."""

    BASE_URL = "https://api.binance.com"

    def __init__(self, symbol: str, interval: str, limit: int = 200):
        self.symbol = symbol.upper()
        self.interval = interval
        self.limit = limit

    def fetch_klines(self) -> list[dict]:
        """Fetch latest klines from Binance. Returns list of dicts with OHLCV."""
        endpoint = (
            f"{self.BASE_URL}/api/v3/klines"
            f"?symbol={self.symbol}&interval={self.interval}&limit={self.limit}"
        )
        req = Request(endpoint, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())

        klines = []
        for k in data:
            klines.append({
                "time": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
            })
        return klines

    def fetch_ticker(self) -> dict:
        """Fetch latest 24hr ticker (current price)."""
        endpoint = f"{self.BASE_URL}/api/v3/ticker/24hr?symbol={self.symbol}"
        req = Request(endpoint, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())

    def fetch_current_price(self) -> float:
        """Quick helper to get the latest price."""
        endpoint = f"{self.BASE_URL}/api/v3/ticker/price?symbol={self.symbol}"
        req = Request(endpoint, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            return float(data["price"])


# ---------------------------------------------------------------------------
# Technical indicators (vectorised helpers)
# ---------------------------------------------------------------------------


def sma(series: list[float], period: int) -> list[Optional[float]]:
    """Simple Moving Average."""
    result: list[Optional[float]] = []
    for i in range(len(series)):
        if i < period - 1:
            result.append(None)
        else:
            result.append(sum(series[i - period + 1 : i + 1]) / period)
    return result


def ema(series: list[float], period: int) -> list[float]:
    """Exponential Moving Average."""
    multiplier = 2.0 / (period + 1)
    result: list[float] = []
    for i in range(len(series)):
        if i == 0:
            result.append(series[i])
        else:
            result.append((series[i] - result[-1]) * multiplier + result[-1])
    return result


def rsi(series: list[float], period: int = 14) -> list[Optional[float]]:
    """Relative Strength Index."""
    deltas = [series[i] - series[i - 1] for i in range(1, len(series))]
    result: list[Optional[float]] = [None] * period
    gains: list[float] = []
    losses: list[float] = []

    for i, d in enumerate(deltas):
        if d > 0:
            gains.append(d)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(d))

    for i in range(period, len(deltas) + 1):
        avg_gain = sum(gains[i - period : i]) / period
        avg_loss = sum(losses[i - period : i]) / period
        if avg_loss == 0:
            result.append(100.0)
        else:
            rs = avg_gain / avg_loss
            result.append(100.0 - (100.0 / (1.0 + rs)))
    return result


def bollinger_bands(
    series: list[float], period: int = 20, std_mult: float = 2.0
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    """Returns (middle, upper, lower) bands."""
    middle = sma(series, period)
    upper: list[Optional[float]] = []
    lower: list[Optional[float]] = []
    for i in range(len(series)):
        if middle[i] is None:
            upper.append(None)
            lower.append(None)
        else:
            window = series[i - period + 1 : i + 1]
            variance = sum((x - middle[i]) ** 2 for x in window) / period
            std = math.sqrt(variance)
            upper.append(middle[i] + std_mult * std)
            lower.append(middle[i] - std_mult * std)
    return middle, upper, lower


def atr(high: list[float], low: list[float], close: list[float], period: int = 14) -> list[Optional[float]]:
    """Average True Range."""
    tr: list[float] = [0.0]
    for i in range(1, len(close)):
        hl = high[i] - low[i]
        hc = abs(high[i] - close[i - 1])
        lc = abs(low[i] - close[i - 1])
        tr.append(max(hl, hc, lc))
    result: list[Optional[float]] = [None] * (period - 1)
    for i in range(period - 1, len(tr)):
        result.append(sum(tr[i - period + 1 : i + 1]) / period)
    return result


# ---------------------------------------------------------------------------
# Market Regime Classifier
# ---------------------------------------------------------------------------
# BUG FIX: Changed `or` to `and` in BEAR detection.
#   OLD: if s20 < s200 or volatility > threshold  -> BEAR (wrong: high vol alone triggers bear)
#   NEW: if s20 < s200 and volatility > threshold -> BEAR (correct: both conditions required)


class RegimeClassifier:
    """Classifies market regime as BULL, BEAR, or NEUTRAL based on SMA trend + volatility."""

    BULL = "BULL"
    BEAR = "BEAR"
    NEUTRAL = "NEUTRAL"

    def __init__(self, vol_threshold_percentile: float = 40):
        self.vol_threshold_percentile = vol_threshold_percentile

    def classify(self, closes: list[float], highs: list[float], lows: list[float]) -> str:
        if len(closes) < 200:
            return self.NEUTRAL

        s20 = sma(closes, 20)[-1]
        s200 = sma(closes, 200)[-1]
        if s20 is None or s200 is None:
            return self.NEUTRAL

        # Volatility: standard deviation of returns over last 20 bars
        returns = [abs(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes))]
        recent_returns = returns[-20:]
        vol = (sum(recent_returns) / len(recent_returns)) * 100  # as %

        # Threshold: top quartile of vol over the full lookback
        sorted_vols = sorted(
            [sum(returns[i : i + 20]) / 20 * 100 for i in range(0, len(returns) - 20)]
        )
        threshold = sorted_vols[int(len(sorted_vols) * self.vol_threshold_percentile / 100)]

        # BUG FIX: 'and' replaces 'or' — both trend AND volatility must agree
        if s20 > s200 and vol < threshold:
            return self.BULL
        elif s20 < s200 and vol > threshold:
            return self.BEAR
        return self.NEUTRAL


# ---------------------------------------------------------------------------
# Base Strategy
# ---------------------------------------------------------------------------


@dataclass
class Signal:
    action: str  # "BUY", "SELL", or "HOLD"
    confidence: float = 0.0  # 0.0 to 1.0
    reason: str = ""


class BaseStrategy:
    """All strategies inherit this and implement predict()."""

    def __init__(self, name: str):
        self.name = name

    def predict(self, closes: list[float], highs: list[float], lows: list[float]) -> Signal:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Strategy 1: Trend-Following (SMA Crossover)
# ---------------------------------------------------------------------------


class TrendFollowing(BaseStrategy):
    """Buy when fast SMA crosses above slow SMA, sell when it crosses below."""

    def __init__(self, fast: int = 20, slow: int = 200):
        super().__init__("TrendFollowing")
        self.fast = fast
        self.slow = slow
        self.prev_fast: Optional[float] = None
        self.prev_slow: Optional[float] = None

    def predict(self, closes: list[float], highs: list[float], lows: list[float]) -> Signal:
        fast_ma = sma(closes, self.fast)
        slow_ma = sma(closes, self.slow)

        curr_fast = fast_ma[-1]
        curr_slow = slow_ma[-1]
        if curr_fast is None or curr_slow is None:
            return Signal("HOLD")

        if self.prev_fast is not None and self.prev_slow is not None:
            if self.prev_fast <= self.prev_slow and curr_fast > curr_slow:
                conf = min(abs(curr_fast - curr_slow) / curr_slow * 100, 1.0)
                self.prev_fast, self.prev_slow = curr_fast, curr_slow
                return Signal("BUY", conf, f"SMA{cross_up}")
            if self.prev_fast >= self.prev_slow and curr_fast < curr_slow:
                conf = min(abs(curr_fast - curr_slow) / curr_slow * 100, 1.0)
                self.prev_fast, self.prev_slow = curr_fast, curr_slow
                return Signal("SELL", conf, f"SMA{cross_down}")

        self.prev_fast, self.prev_slow = curr_fast, curr_slow
        return Signal("HOLD")


# ---------------------------------------------------------------------------
# Strategy 2: Mean-Reversion (Bollinger Bands)
# ---------------------------------------------------------------------------


class MeanReversion(BaseStrategy):
    """Buy when price touches lower band, sell when it touches upper band."""

    def __init__(self, period: int = 20, std_mult: float = 2.0):
        super().__init__("MeanReversion")
        self.period = period
        self.std_mult = std_mult

    def predict(self, closes: list[float], highs: list[float], lows: list[float]) -> Signal:
        mid, upper, lower = bollinger_bands(closes, self.period, self.std_mult)
        curr_price = closes[-1]
        curr_upper = upper[-1]
        curr_lower = lower[-1]
        curr_mid = mid[-1]

        if curr_upper is None or curr_lower is None or curr_mid is None:
            return Signal("HOLD")

        bandwidth = (curr_upper - curr_lower) / curr_mid
        if bandwidth < 0.02:
            return Signal("HOLD")

        if curr_price <= curr_lower:
            dist = (curr_lower - curr_price) / curr_lower
            conf = min(dist * 10, 1.0)
            return Signal("BUY", conf, "Price at lower BB")
        elif curr_price >= curr_upper:
            dist = (curr_price - curr_upper) / curr_upper
            conf = min(dist * 10, 1.0)
            return Signal("SELL", conf, "Price at upper BB")

        if curr_price < curr_mid:
            dist_from_mid = (curr_mid - curr_price) / curr_mid
            conf = dist_from_mid * 0.5
            if dist_from_mid > 0.02:
                return Signal("BUY", conf, "Price below BB mid")
        elif curr_price > curr_mid:
            dist_from_mid = (curr_price - curr_mid) / curr_mid
            conf = dist_from_mid * 0.5
            if dist_from_mid > 0.02:
                return Signal("SELL", conf, "Price above BB mid")

        return Signal("HOLD")


# ---------------------------------------------------------------------------
# Strategy 3: Momentum (RSI)
# ---------------------------------------------------------------------------


class Momentum(BaseStrategy):
    """Buy when RSI is oversold, sell when RSI is overbought."""

    def __init__(self, period: int = 14, overbought: float = 70, oversold: float = 30):
        super().__init__("Momentum")
        self.period = period
        self.overbought = overbought
        self.oversold = oversold

    def predict(self, closes: list[float], highs: list[float], lows: list[float]) -> Signal:
        rsi_vals = rsi(closes, self.period)
        curr_rsi = rsi_vals[-1]
        prev_rsi = rsi_vals[-2] if len(rsi_vals) >= 2 else None

        if curr_rsi is None:
            return Signal("HOLD")

        if curr_rsi <= self.oversold and (prev_rsi is not None and prev_rsi < curr_rsi):
            conf = min((self.oversold - curr_rsi) / self.oversold, 1.0)
            return Signal("BUY", conf, f"RSI oversold ({curr_rsi:.1f})")
        elif curr_rsi >= self.overbought and (prev_rsi is not None and prev_rsi > curr_rsi):
            conf = min((curr_rsi - self.overbought) / (100 - self.overbought), 1.0)
            return Signal("SELL", conf, f"RSI overbought ({curr_rsi:.1f})")

        return Signal("HOLD")


# ---------------------------------------------------------------------------
# Paper Trader (risk management, position sizing, trade tracking)
# ---------------------------------------------------------------------------


@dataclass
class Trade:
    entry_time: str
    entry_price: float
    size_btc: float
    position_value: float
    stop_loss: float
    take_profit: float
    strategy: str
    direction: str  # "LONG" or "SHORT"
    exit_time: Optional[str] = None
    exit_price: Optional[float] = None
    pnl: Optional[float] = None
    pnl_pct: Optional[float] = None
    exit_reason: str = ""


class PaperTrader:
    """Simulates trades with risk controls: position sizing, stop-loss, take-profit."""

    def __init__(self, config: dict):
        self.capital = config["initial_capital"]
        self.risk_per_trade = config["risk_per_trade"]
        self.stop_loss_pct = config["stop_loss_pct"]
        self.take_profit_pct = config["take_profit_pct"]
        self.csv_path = config["csv_path"]
        self.open_trades: dict[str, Trade] = {}  # keyed by strategy name
        self.closed_trades: list[Trade] = []
        self.trade_id = 0

    def position_size(self, price: float, atr_val: float) -> float:
        """Calculate BTC position size based on risk per trade."""
        risk_amount = self.capital * self.risk_per_trade
        if atr_val <= 0:
            return risk_amount / (price * self.stop_loss_pct)
        stop_distance = max(atr_val * 2, price * self.stop_loss_pct)
        return risk_amount / stop_distance

    def open_trade(self, signal: Signal, price: float, atr_val: float, strategy: str, timestamp: str):
        if signal.action == "HOLD":
            return
        if strategy in self.open_trades:
            return

        direction = "LONG" if signal.action == "BUY" else "SHORT"

        if direction == "LONG":
            stop_loss = price * (1 - self.stop_loss_pct)
            take_profit = price * (1 + self.take_profit_pct)
        else:
            stop_loss = price * (1 + self.stop_loss_pct)
            take_profit = price * (1 - self.take_profit_pct)

        btc_size = self.position_size(price, atr_val)
        position_value = btc_size * price

        if position_value > self.capital:
            btc_size = self.capital / price
            position_value = self.capital

        if btc_size <= 0 or position_value <= 0:
            return

        self.capital -= position_value
        self.trade_id += 1
        trade = Trade(
            entry_time=timestamp,
            entry_price=price,
            size_btc=btc_size,
            position_value=position_value,
            stop_loss=stop_loss,
            take_profit=take_profit,
            strategy=strategy,
            direction=direction,
        )
        self.open_trades[strategy] = trade

    def check_exits(self, price: float, high: float, low: float, timestamp: str) -> list[Trade]:
        """Check stop-loss and take-profit for all open trades."""
        closed: list[Trade] = []
        for strategy, trade in list(self.open_trades.items()):
            exit_reason = None
            if trade.direction == "LONG":
                if low <= trade.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = trade.stop_loss
                elif high >= trade.take_profit:
                    exit_reason = "take_profit"
                    exit_price = trade.take_profit
            else:
                if high >= trade.stop_loss:
                    exit_reason = "stop_loss"
                    exit_price = trade.stop_loss
                elif low <= trade.take_profit:
                    exit_reason = "take_profit"
                    exit_price = trade.take_profit

            if exit_reason is not None:
                trade.exit_time = timestamp
                trade.exit_price = exit_price
                trade.pnl = (exit_price - trade.entry_price) * trade.size_btc * (
                    1 if trade.direction == "LONG" else -1
                )
                trade.pnl_pct = (
                    (exit_price - trade.entry_price) / trade.entry_price * 100
                ) * (1 if trade.direction == "LONG" else -1)
                trade.exit_reason = exit_reason
                self.capital += trade.position_value + trade.pnl
                closed.append(trade)
                self.closed_trades.append(trade)
                del self.open_trades[strategy]

        return closed

    def force_close_all(self, price: float, timestamp: str):
        """Close all remaining open trades at current price."""
        for strategy, trade in list(self.open_trades.items()):
            trade.exit_time = timestamp
            trade.exit_price = price
            trade.pnl = (price - trade.entry_price) * trade.size_btc * (
                1 if trade.direction == "LONG" else -1
            )
            trade.pnl_pct = ((price - trade.entry_price) / trade.entry_price * 100) * (
                1 if trade.direction == "LONG" else -1
            )
            trade.exit_reason = "force_close"
            self.capital += trade.position_value + trade.pnl
            self.closed_trades.append(trade)
        self.open_trades.clear()


# ---------------------------------------------------------------------------
# Reporter (CSV + performance summary)
# ---------------------------------------------------------------------------


class Reporter:
    """Generates CSV trade log and prints performance summary."""

    def __init__(self, csv_path: str):
        self.csv_path = csv_path
        self._write_header()

    def _write_header(self):
        header = (
            "entry_time,exit_time,strategy,direction,entry_price,exit_price,"
            "size_btc,position_value,stop_loss,take_profit,pnl,pnl_pct,exit_reason\n"
        )
        exists = os.path.exists(self.csv_path)
        if not exists:
            with open(self.csv_path, "w") as f:
                f.write(header)

    def record_trade(self, trade: Trade):
        line = (
            f"{trade.entry_time},{trade.exit_time or ''},{trade.strategy},"
            f"{trade.direction},{trade.entry_price:.2f},{trade.exit_price or ''},"
            f"{trade.size_btc:.6f},{trade.position_value:.2f},"
            f"{trade.stop_loss:.2f},{trade.take_profit:.2f},"
            f"{trade.pnl or ''},{trade.pnl_pct or ''},{trade.exit_reason}\n"
        )
        with open(self.csv_path, "a") as f:
            f.write(line)

    def print_summary(self, trades: list[Trade], initial_capital: float, final_capital: float):
        total_trades = len(trades)
        winning = [t for t in trades if t.pnl is not None and t.pnl > 0]
        losing = [t for t in trades if t.pnl is not None and t.pnl <= 0]
        win_rate = len(winning) / total_trades * 100 if total_trades > 0 else 0
        total_pnl = final_capital - initial_capital
        avg_win = sum(t.pnl for t in winning) / len(winning) if winning else 0
        avg_loss = sum(t.pnl for t in losing) / len(losing) if losing else 0
        profit_factor = abs(sum(t.pnl for t in winning) / sum(t.pnl for t in losing)) if losing and sum(t.pnl for t in losing) != 0 else float("inf")

        # Per-strategy breakdown
        strategies = {}
        for t in trades:
            strategies.setdefault(t.strategy, []).append(t)

        print("\n" + "=" * 60)
        print("  PERFORMANCE SUMMARY")
        print("=" * 60)
        print(f"  Initial Capital:  ${initial_capital:>10,.2f}")
        print(f"  Final Capital:    ${final_capital:>10,.2f}")
        print(f"  Total P&L:        ${total_pnl:>+10,.2f}")
        print(f"  Return:           {total_pnl / initial_capital * 100:>+9.2f}%")
        print(f"  Total Trades:     {total_trades:>10d}")
        print(f"  Win Rate:         {win_rate:>9.1f}%")
        print(f"  Avg Win:          ${avg_win:>+10,.2f}")
        print(f"  Avg Loss:         ${avg_loss:>+10,.2f}")
        print(f"  Profit Factor:    {profit_factor:>10.2f}")
        print("-" * 60)

        for strat_name, strat_trades in strategies.items():
            s_total = len(strat_trades)
            s_win = [t for t in strat_trades if t.pnl is not None and t.pnl > 0]
            s_pnl = sum(t.pnl for t in strat_trades if t.pnl is not None)
            s_win_rate = len(s_win) / s_total * 100 if s_total > 0 else 0
            print(f"  [{strat_name}]  Trades: {s_total}  WinRate: {s_win_rate:.1f}%  P&L: ${s_pnl:>+,.2f}")

        print("=" * 60)
        print(f"  Trade log saved to: {self.csv_path}")
        print("=" * 60 + "\n")


# ---------------------------------------------------------------------------
# Orchestrator (coordinates everything)
# ---------------------------------------------------------------------------


class Orchestrator:
    """Fetches data, runs strategies, manages trades, reports results."""

    def __init__(self, config: dict = None):
        self.config = config or CONFIG

        self.client = BinanceClient(
            self.config["symbol"],
            self.config["interval"],
            self.config["lookback_bars"],
        )

        self.regime = RegimeClassifier(self.config["regime_vol_threshold"])

        self.strategies: list[BaseStrategy] = [
            TrendFollowing(self.config["sma_fast"], self.config["sma_slow"]),
            MeanReversion(self.config["bb_period"], self.config["bb_std"]),
            Momentum(self.config["rsi_period"], self.config["rsi_overbought"], self.config["rsi_oversold"]),
        ]

        self.trader = PaperTrader(self.config)
        self.reporter = Reporter(self.config["csv_path"])

    def run(self):
        print(f"\n  Starting paper trading engine for {self.config['symbol']}")
        print(f"  Interval: {self.config['interval']}  |  Capital: ${self.config['initial_capital']:,.2f}")
        print(f"  Strategies: {[s.name for s in self.strategies]}")
        print("-" * 60)

        klines = self.client.fetch_klines()
        closes = [k["close"] for k in klines]
        highs = [k["high"] for k in klines]
        lows = [k["low"] for k in klines]

        regime = self.regime.classify(closes, highs, lows)
        print(f"  Market Regime: {regime}\n")

        # Compute ATR for position sizing
        atr_vals = atr(highs, lows, closes, 14)
        current_atr = atr_vals[-1] if atr_vals[-1] is not None else closes[-1] * 0.02

        timestamp = datetime.fromtimestamp(klines[-1]["time"] / 1000).strftime("%Y-%m-%d %H:%M:%S")
        current_price = closes[-1]

        # Collect votes from all strategies
        signals: list[tuple[BaseStrategy, Signal]] = []
        for strat in self.strategies:
            sig = strat.predict(closes, highs, lows)
            if sig.action != "HOLD":
                signals.append((strat, sig))
                print(f"  [{strat.name}] {sig.action} (conf: {sig.confidence:.2f}) — {sig.reason}")

        # If BULL regime, favor LONG signals; if BEAR, favor SHORT
        if signals:
            best_signal = max(signals, key=lambda x: x[1].confidence)
            strat, sig = best_signal

            # Regime filter
            if regime == "BEAR" and sig.action == "BUY":
                print(f"  [ORCH] Suppressed BUY — regime is BEAR")
                sig = Signal("HOLD")
            elif regime == "BULL" and sig.action == "SELL":
                print(f"  [ORCH] Suppressed SELL — regime is BULL")
                sig = Signal("HOLD")

            if sig.action != "HOLD":
                self.trader.open_trade(sig, current_price, current_atr, strat.name, timestamp)
                if sig.action == "BUY":
                    print(f"  [ORCH] OPENED LONG  | ${current_price:,.2f} | {strat.name}")
                else:
                    print(f"  [ORCH] OPENED SHORT | ${current_price:,.2f} | {strat.name}")

        # Check stops/targets on existing trades
        closed = self.trader.check_exits(current_price, highs[-1], lows[-1], timestamp)
        for trade in closed:
            self.reporter.record_trade(trade)
            pnl_str = f"+${trade.pnl:,.2f}" if trade.pnl and trade.pnl >= 0 else f"-${abs(trade.pnl):,.2f}" if trade.pnl else "$0.00"
            print(f"  [EXIT] {trade.strategy} {trade.direction} CLOSED — {trade.exit_reason} | P&L: {pnl_str}")

        # Final reporting
        all_trades = self.trader.closed_trades
        self.reporter.print_summary(all_trades, self.config["initial_capital"], self.trader.capital)


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def main():
    import sys

    if "--help" in sys.argv or "-h" in sys.argv:
        print(
            """Usage: python crypto_paper_trader.py [options]

Options:
  --symbol SYMBOL      Trading pair (default: BTCUSDT)
  --interval INTERVAL  Candle interval: 1m,5m,15m,30m,1h,4h,1d (default: 1h)
  --capital AMOUNT     Initial capital in USDT (default: 10000)
  --csv PATH           Path to CSV trade log (default: paper_trades.csv)
  --help, -h           Show this help
"""
        )
        return

    cfg = dict(CONFIG)
    for i, arg in enumerate(sys.argv):
        if arg == "--symbol" and i + 1 < len(sys.argv):
            cfg["symbol"] = sys.argv[i + 1].upper()
        elif arg == "--interval" and i + 1 < len(sys.argv):
            cfg["interval"] = sys.argv[i + 1]
        elif arg == "--capital" and i + 1 < len(sys.argv):
            cfg["initial_capital"] = float(sys.argv[i + 1])
        elif arg == "--csv" and i + 1 < len(sys.argv):
            cfg["csv_path"] = sys.argv[i + 1]

    engine = Orchestrator(cfg)
    engine.run()


if __name__ == "__main__":
    main()
