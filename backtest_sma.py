import pandas as pd
import numpy as np
import json

FAST, SLOW = 20, 200
COST = 0.001

# --- Load real hourly BTC data ---
with open('/home/morion/crypto/btc_hourly_701.json') as f:
    data = json.load(f)

prices = [candle['close'] for candle in data]

df = pd.DataFrame({'close': prices})
df['sma20']  = df['close'].rolling(FAST).mean()
df['sma200'] = df['close'].rolling(SLOW).mean()
df['signal'] = np.where(df['sma20'] > df['sma200'], 1, -1)
df['pos']    = df['signal'].shift(1)

df['ret']        = df['close'].pct_change()
df['strat_ret']  = df['pos'] * df['ret']

flip = df['pos'].diff().fillna(0).abs()
df['strat_ret'] -= flip * COST

df = df.iloc[SLOW:].copy()

# --- Metrics ---------------------------------------------------------------
trades     = int(flip.iloc[SLOW:].sum())
win_rate   = (df['strat_ret'] > 0).sum() / (df['strat_ret'] != 0).sum()

cum        = (1 + df['strat_ret']).cumprod()
dd         = cum / cum.cummax() - 1
max_dd     = dd.min()

ann_factor = np.sqrt(365 * 24)
sharpe     = ann_factor * df['strat_ret'].mean() / df['strat_ret'].std()

gains      = df.loc[df['strat_ret'] > 0, 'strat_ret'].sum()
losses     = df.loc[df['strat_ret'] < 0, 'strat_ret'].abs().sum()
pf         = gains / losses if losses != 0 else float('inf')

print(f"Total trades:       {trades}")
print(f"Win rate:           {win_rate:.2%}")
print(f"Max drawdown:       {max_dd:.2%}")
print(f"Sharpe ratio (ann): {sharpe:.2f}")
print(f"Profit factor:      {pf:.2f}")
