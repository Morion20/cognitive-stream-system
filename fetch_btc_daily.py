import ccxt
import pandas as pd
import os
from datetime import datetime

exchange = ccxt.binance()
since = exchange.parse8601((datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - pd.DateOffset(years=2)).strftime('%Y-%m-%dT%H:%M:%SZ'))
candles = exchange.fetch_ohlcv('BTC/USDT', '1d', since=since, limit=500)

df = pd.DataFrame(candles, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
df.set_index('timestamp', inplace=True)

df.to_csv(os.path.expanduser('~/projects/crypto/BTC_USDT_daily.csv'))

print(f"Date range: {df.index[0].date()} to {df.index[-1].date()}")
print(f"Close price range: {df['close'].min():.2f} to {df['close'].max():.2f}")
