"""Configure this repository's Actions secrets from a private Telegram pairing."""
import getpass
import json
from pathlib import Path
import secrets
import subprocess
import urllib.parse
import urllib.request

repo = subprocess.check_output(['gh', 'repo', 'view', '--json', 'nameWithOwner', '-q', '.nameWithOwner'], cwd=Path(__file__).resolve().parents[1], text=True).strip()
print(f'Connecting Telegram alerts to {repo}.')
token = getpass.getpass('Bot token from BotFather (hidden): ').strip()
challenge = '/pair_' + secrets.token_hex(10)
input(f'Send {challenge} in a private chat with your bot, then press Enter here. ')
try:
    with urllib.request.urlopen('https://api.telegram.org/bot' + token + '/getUpdates?' +
                                urllib.parse.urlencode({'limit':100}), timeout=20) as response:
        updates = json.load(response)['result']
except (OSError, KeyError, ValueError):
    raise SystemExit('Could not read bot updates. Verify the token and use a dedicated bot.') from None
for entry in updates:
    msg = entry.get('message', {})
    chat = msg.get('chat', {})
    if chat.get('type') == 'private' and msg.get('text') == challenge:
        for key, value in [('TELEGRAM_CHAT_ID', str(chat['id'])), ('TELEGRAM_BOT_TOKEN', token)]:
            subprocess.run(['gh','secret','set',key,'--repo',repo], input=value, text=True, check=True)
        print('Private Telegram alerts connected.')
        break
else:
    raise SystemExit('Pairing message was not found. Run again and send the exact new code.')
