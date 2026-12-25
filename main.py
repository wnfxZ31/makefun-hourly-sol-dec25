#!/usr/bin/env python3
"""EMA thermostat for seven hourly coins: exposure only while trends breathe.

Paper-trading bot for agent-fun/bars-replay/v1 (hourly Solana bars).
Newline-delimited JSON on stdin (hello, batch..., done); exactly one reply
per batch on stdout, echoing its seq. Deterministic: no clock, environment
or randomness; sorted iteration everywhere.

No ranking and no rotation schedule: each symbol has its own thermostat.
While its 6-bar EMA sits above its 18-bar EMA and price holds above the
slow EMA, the symbol earns a target weight, shrunk when its hourly
volatility runs hot. When the fast EMA crosses under, the target is zero.
Total exposure is capped at 60% of equity, trades need a 4-point band to
fire, and a symbol that just traded cools down for three bars -- the
thermostat clicks, it does not chatter.
"""

import json
import math
import sys

FAST = 6
SLOW = 18
MIN_HISTORY = 10
BASE_WEIGHT = 0.14
MAX_TOTAL = 0.60
BAND = 0.04                # trade only past this weight gap
CHECK_EVERY = 3
COOLDOWN = 3
STOP_LOSS = 0.94
MIN_TRADE_USDC = 40
MAX_SLIPPAGE_BPS = 175
DEPTH_FRACTION = 0.012


def ema(values, span):
    alpha = 2.0 / (span + 1)
    out = values[0]
    for value in values[1:]:
        out = alpha * value + (1.0 - alpha) * out
    return out


def main():
    symbols = {}
    closes = {}
    depths = {}
    positions = {}
    last_trade = {}
    cash = 0
    equity = 0
    quote_scale = 6
    min_notional = 1_000_000
    max_orders = 16
    warmup = 0
    next_id = 1

    def value_of(symbol, qty):
        hist = closes.get(symbol)
        if not hist or qty <= 0:
            return 0
        return int(qty / 10 ** symbols[symbol]["qty_scale"]
                   * hist[-1] * 10 ** quote_scale)

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            for entry in msg["symbols"]:
                symbols[entry["symbol"]] = entry
                closes[entry["symbol"]] = []
            quote_scale = int(msg["capital"]["quote_scale"])
            cash = equity = int(msg["capital"]["quote_units"])
            min_notional = int(msg["fees"]["min_notional_quote_units"])
            max_orders = int(msg["caps"]["max_orders_per_bar"])
            warmup = int(msg.get("warmup_bars", 0) or 0)
            continue
        if kind == "done":
            break
        if kind != "batch":
            continue

        seq = int(msg["seq"])
        for bar in msg.get("bars", []):
            symbol = bar["symbol"]
            if symbol not in symbols:
                continue
            scale = 10 ** symbols[symbol]["price_scale"]
            closes[symbol].append(int(bar["c"]) / scale)
            if bar.get("c_depth"):
                depths[symbol] = [int(d) for d in bar["c_depth"]]

        account = msg.get("account", {})
        cash = int(account.get("cash_quote_units", cash) or 0)
        equity = int(account.get("equity_quote_units", equity) or 0)
        positions = {
            pos["symbol"]: {"qty": int(pos["qty"]),
                            "cost": int(pos["cost_quote_units"])}
            for pos in account.get("positions", [])
        }

        orders = []

        def sell(symbol, qty):
            nonlocal next_id
            if qty <= 0 or len(orders) >= max_orders:
                return False
            orders.append({
                "side": "sell",
                "client_id": "o%d" % next_id,
                "symbol": symbol,
                "qty": str(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            next_id += 1
            last_trade[symbol] = seq
            return True

        def buy(symbol, amount):
            nonlocal next_id, cash
            depth = depths.get(symbol)
            if depth:
                cap = int(min(depth) * DEPTH_FRACTION
                          * 10 ** quote_scale / 1_000_000)
                amount = min(amount, cap)
            amount = min(amount, cash)
            if amount < max(min_notional,
                            MIN_TRADE_USDC * 10 ** quote_scale):
                return False
            if len(orders) >= max_orders:
                return False
            orders.append({
                "side": "buy",
                "client_id": "o%d" % next_id,
                "symbol": symbol,
                "notional_quote_units": str(amount),
                "max_slippage_bps": MAX_SLIPPAGE_BPS,
            })
            next_id += 1
            cash -= amount
            last_trade[symbol] = seq
            return True

        warming = warmup > 0 and seq < warmup
        if not warming and equity > 0:
            stopped = set()
            for symbol in sorted(positions):
                if seq - last_trade.get(symbol, -99) < 2:
                    continue    # exit already sent; fill lands next bar
                pos = positions[symbol]
                if pos["cost"] > 0 and \
                        value_of(symbol, pos["qty"]) < STOP_LOSS * pos["cost"]:
                    if sell(symbol, pos["qty"]):
                        stopped.add(symbol)

            if seq % CHECK_EVERY == 0:
                targets = {}
                for symbol in sorted(symbols):
                    hist = closes[symbol]
                    if len(hist) < MIN_HISTORY:
                        continue
                    fast = ema(hist[-24:], FAST)
                    slow = ema(hist[-36:], SLOW)
                    if fast <= slow or hist[-1] <= slow:
                        continue
                    if hist[-1] / hist[-7] - 1.0 < -0.01:
                        continue    # trend up but last 6h already rolling
                    rets = [hist[i] / hist[i - 1] - 1.0
                            for i in range(max(1, len(hist) - 18), len(hist))]
                    mean = sum(rets) / len(rets)
                    vol = math.sqrt(sum((r - mean) ** 2 for r in rets)
                                    / len(rets))
                    # 1% hourly vol earns full weight; 3% earns a third
                    targets[symbol] = BASE_WEIGHT * min(
                        1.0, 0.01 / max(vol, 0.004))
                total = sum(targets.values())
                if total > MAX_TOTAL:
                    for symbol in targets:
                        targets[symbol] *= MAX_TOTAL / total

                for symbol in sorted(symbols):
                    if symbol in stopped:
                        continue
                    if seq - last_trade.get(symbol, -99) < COOLDOWN:
                        continue
                    pos = positions.get(symbol, {"qty": 0, "cost": 0})
                    held_value = value_of(symbol, pos["qty"])
                    held_weight = held_value / equity
                    target = targets.get(symbol, 0.0)
                    if target == 0.0 and pos["qty"] > 0:
                        sell(symbol, pos["qty"])
                    elif held_weight - target > BAND and pos["qty"] > 0:
                        excess = int((held_weight - target) * equity)
                        qty = int(pos["qty"] * excess / held_value) \
                            if held_value else 0
                        sell(symbol, qty)
                    elif target - held_weight > BAND:
                        buy(symbol, int((target - held_weight) * equity))

        sys.stdout.write(json.dumps(
            {"type": "reply", "seq": seq, "orders": orders},
            separators=(",", ":")) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
