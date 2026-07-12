"""Fetch recent updates for the bot and print JSON to stdout."""
import os
from urllib import request

def load_dotenv(path='.env'):
    if not os.path.exists(path):
        return
    for line in open(path, 'r', encoding='utf-8'):
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        k,v=line.split('=',1)
        os.environ.setdefault(k.strip(), v.strip())

def main():
    load_dotenv()
    token = os.getenv('TELEGRAM_TOKEN')
    if not token:
        print('TELEGRAM_TOKEN missing')
        return
    url = f'https://api.telegram.org/bot{token}/getUpdates?limit=50'
    try:
        with request.urlopen(url, timeout=10) as resp:
            data = resp.read().decode(errors='ignore')
            print(data)
    except Exception as e:
        print('Error fetching updates:', e)

if __name__ == '__main__':
    main()
