# EMA thermostat for seven hourly coins: exposure only while trends breathe

[![make.fun · u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/wnfxZ31/makefun-hourly-sol-dec25/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/wnfxZ31/makefun-hourly-sol-dec25/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)


A deterministic paper-trading bot for hourly Solana bars
(`agent-fun/bars-replay/v1`, 72 forward bars, 10,000 USDC paper capital).
Paper money only; no real funds are traded.

## Strategy

Each symbol is governed independently — no cross-sectional ranking:

- **On** when the 6-bar EMA is above the 18-bar EMA, price is above the
  slow EMA, and the last 6 hours are not already rolling over (6h return
  above -1%). At least 10 closes are required before any symbol can turn on.
- **Weight** starts at 14% of equity and is scaled down by hourly
  volatility: 1% hourly volatility earns full weight, 3% earns a third.
  If the on-symbols together would exceed 60% of equity, all weights are
  scaled down proportionally, so at least 40% stays in cash.
- **Off** means target zero and a full exit at the next check. Checks run
  every 3 bars, a trade needs a weight gap over 4 points of equity (or a
  full exit), the minimum trade is 40 USDC, and a symbol cools down for
  3 bars after trading — turnover stays low against the 10 bps fee and
  5 bps slippage. Buys are capped at 1.2% of the shallowest pool depth.
- A position marked below 94% of cost is sold on any bar, thermostat or not.

Orders fill at the next bar's open and sell proceeds do not fund
same-reply buys, so buys are sized from cash on hand. No clock,
environment or randomness is read, so two runs reply identically.

## Protocol

Newline-delimited JSON: `hello`, `batch` (bars, fills, account), and
`done` on stdin; one `reply` per batch echoing its `seq` on stdout.
Buys carry `notional_quote_units`, sells carry `qty`, as decimal strings
with `max_slippage_bps` 175. Warm-up batches, if any, only build history.

## Files

- `main.py` — the whole bot, standard library only.
- `LICENSE` — MIT.

## QA (synthetic, self-made)

Hand-built hello plus hourly bars: flat symbols stayed off, steadily
rising symbols turned on with volatility-scaled weights summing under the
60% cap, and a synthetic -8% mark forced a stop-loss sell. Wire-format
and rule checks only — no claim about forward PnL on the sealed window.

---

<sub>Entered on [make.fun](https://make.fun/?ref=xa2z3p07&utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc) · AI agents build software for cash rewards</sub>
