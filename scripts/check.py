"""Refresh public opportunities and deliver queued Telegram alerts."""
import argparse
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import escape, unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEED = ROOT / 'dist/opportunities.html'
STATE = ROOT / 'monitor-state.json'
SWAG = re.compile(r'\b(swags?|merchandise|t-shirts?|goodies|swag kits?)\b', re.I)


def read(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'SwagShelf/1.0'}), timeout=45) as response:
                return response.read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def plain(value):
    return ' '.join(unescape(re.sub('<[^>]*>', ' ', value or '')).split())


def active(row, now):
    rules = row.get('regnRequirements') or {}
    if row.get('isPaid') is not False or row.get('regn_open') != 1:
        return
    end = rules.get('end_regn_dt')
    start = rules.get('start_regn_dt')
    if not end or datetime.fromisoformat(end) <= now or (start and datetime.fromisoformat(start) > now):
        return
    details = plain(row.get('details'))
    rewards = plain(' '.join(str(p.get('others') or '') for p in row.get('prizes') or []))
    matches = SWAG.search(rewards) or SWAG.search(details)
    reward_note = ''
    if matches:
        source = rewards if SWAG.search(rewards) else details
        start = max(0, matches.start() - 90)
        stop = min(len(source), matches.end() + 130)
        reward_note = ('…' if start else '') + source[start:stop].strip() + ('…' if stop < len(source) else '')
    hack = row.get('type') == 'hackathons'
    if not hack and not matches:
        return
    path = row.get('public_url', '')
    if not re.fullmatch(r'[\w/-]+', path):
        return
    lo = rules.get('min_team_size')
    hi = rules.get('max_team_size')
    mode, label = 'unknown', 'Check team rules'
    if lo and hi:
        mode = 'solo' if hi == 1 else 'solo team' if lo == 1 else 'team'
        label = {'solo': 'Solo', 'solo team': f'Solo or team up to {hi}', 'team': f'Team of {lo}–{hi}'}[mode]
    eligibility = ', '.join(f['name'] for f in row.get('filters') or [] if f.get('type') == 'eligible')
    return dict(title=row['title'], url='https://unstop.com/' + path, mode=mode, label=label+' · Free',
                until=end, section='hack' if hack else 'other', source='Unstop',
                note=' '.join(filter(None, [reward_note, eligibility])))


def unstop(now):
    result = {}
    for category in ('hackathons', 'competitions', 'quizzes', 'workshops'):
        page = 1
        while True:
            query = urllib.parse.urlencode(dict(opportunity=category, oppstatus='open', page=page, per_page=100))
            data = json.loads(read('https://unstop.com/api/public/opportunity/search-result?' + query))['data']
            if data['current_page'] != page:
                raise ValueError('Unexpected Unstop pagination')
            for row in data['data']:
                item = active(row, now)
                if item:
                    result[item['url']] = item
            if page >= data['last_page']:
                break
            page += 1
    return result


def google(now):
    items = {}
    rss = ET.fromstring(read('https://discuss.google.dev/c/google-cloud/cloud-announcements/172.rss'))
    for entry in rss.findall('./channel/item'):
        title, url = entry.findtext('title'), entry.findtext('link')
        if url.startswith('https://discuss.google.dev/') and SWAG.search(title):
            items[url] = dict(title=title, url=url, label='Google Arcade · Announcement', mode='unknown',
                              section='google', until='', source='Google', note='Check the announcement for points and redemption requirements.')
    page = 1
    while True:
        data = json.loads(read(f'https://gdg.community.dev/api/event/?page_size=100&page={page}'))
        for event in data['results']:
            url, title = event['url'], event['title']
            if (url.startswith('https://gdg.community.dev/') and datetime.fromisoformat(event['start_date']) > now
                    and event['status'] == 'Published' and SWAG.search(title)):
                items[url] = dict(title=title, url=url, label='GDG · Event announcement', mode='unknown',
                                  section='google', until=event['start_date'], source='GDG',
                                  note='See the chapter page for entry fees, registration and swag terms.')
        if not data['links']['next'] or not data['results'] or all(datetime.fromisoformat(e['start_date']) <= now for e in data['results']):
            break
        page += 1
    return items


def card(item):
    e = {k: escape(v, quote=True) for k, v in item.items()}
    date = f'<p>Registration closes {e["until"]}.</p>' if item['source'] == 'Unstop' else ''
    action = 'Apply on Unstop' if item['source'] == 'Unstop' else 'View announcement'
    return (f'<article class="card" data-participation="{e["mode"]}" data-until="{e["until"]}">'
            f'<span class="badge">{e["label"]}</span><h3>{e["title"]}</h3><p>{e["note"]}</p>{date}'
            f'<a href="{e["url"]}" target="_blank" rel="noopener">{action}</a></article>')


def persist(path, content):
    temp = path.with_suffix('.tmp')
    temp.write_text(content)
    temp.replace(path)


def refresh():
    now = datetime.now(timezone.utc)
    records = unstop(now) | google(now)
    old = FEED.read_text()
    sections = []
    for key, heading in [('other','Open swag opportunities'), ('google','Google swag announcements'), ('hack','Hackathons')]:
        cards = [card(r) for r in sorted(records.values(), key=lambda r: (r['until'], r['title'])) if r['section'] == key]
        sections.append(f'<section><h2>{heading}</h2><div class="items">' + '\n'.join(cards)
                        + '</div><p class="feed-empty" hidden>No matching opportunities.</p></section>')
    if not any(r['section']=='hack' for r in records.values()):
        raise ValueError('No open hackathons returned. Keeping previous feed.')
    feed = re.sub(r'Checked [^<]+', 'Checked '+now.strftime('%d %B %Y at %H:%M UTC'), old, count=1)
    feed = feed[:feed.index('<main>')+6] + '\n'.join(sections) + feed[feed.index('</main>'):]
    state = json.loads(STATE.read_text()) if STATE.exists() else None
    if state is None:
        state = {'seen': [], 'pending': ['Swag Shelf is online. The first check found '+str(len(records))+' listings and announcements. Future alerts cover new finds.']}
    else:
        new = records.keys() - set(state['seen'])
        for url in sorted(new):
            r = records[url]
            state['pending'].append('\n'.join(filter(None, [r['title'],r['label'],r['until'],r['note'][:300],url])))
    state['seen'] = sorted(set(state['seen']) | records.keys())
    persist(FEED, feed)
    persist(STATE, json.dumps(state, ensure_ascii=False, indent=2)+'\n')


def notify():
    token, chat = os.environ['TELEGRAM_BOT_TOKEN'], os.environ['TELEGRAM_CHAT_ID']
    if not token or not chat:
        raise SystemExit('Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in repository Actions secrets.')
    state = json.loads(STATE.read_text())
    while state['pending']:
        batch = []
        for line in state['pending']:
            if batch and len('\n\n'.join(batch+[line])) > 3500:
                break
            batch.append(line)
        body = urllib.parse.urlencode(dict(chat_id=chat,text='\n\n'.join(batch),disable_web_page_preview='true')).encode()
        try:
            with urllib.request.urlopen(f'https://api.telegram.org/bot{token}/sendMessage', data=body, timeout=25) as response:
                if not json.load(response)['ok']:
                    raise ValueError()
        except (OSError, ValueError):
            raise SystemExit('Telegram delivery failed. Check bot access and secrets. Pending messages retained.') from None
        del state['pending'][:len(batch)]
        persist(STATE, json.dumps(state, ensure_ascii=False, indent=2)+'\n')
        time.sleep(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['refresh','notify'])
    (refresh if parser.parse_args().action == 'refresh' else notify)()
