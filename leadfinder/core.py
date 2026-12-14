"""Discovery, bounded website inspection, explainable qualification and persistence."""
import ipaddress
import json
import os
import re
import socket
import sqlite3
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

CITIES = {'poznan': ('Poznań', (52.32, 16.75, 52.51, 17.08)),
          'wroclaw': ('Wrocław', (51.04, 16.80, 51.21, 17.20)),
          'warsaw': ('Warszawa', (52.10, 20.83, 52.38, 21.27))}
UA = 'LeadFinderMVP/1.0 (small-scale public business website audit)'
ATTR = '© OpenStreetMap contributors | https://www.openstreetmap.org/copyright | ODbL'
RULES = {'category': (25, 'Agency category from discovery source'),
         'website': (10, 'Public HTML homepage retrieved'),
         'listings': (25, 'Property listings / offer link found'),
         'form': (20, 'Visible form with multiple input fields found'),
         'multilingual': (10, 'At least two languages in alternate links'),
         'contact': (10, 'Contact page link found')}
OPPS = {'listings': 'Explore automated listing search and recommendations.',
        'form': 'Explore routing and qualifying incoming enquiries.',
        'multilingual': 'Explore multilingual enquiry assistance.',
        'contact': 'Explore a unified inbound contact workflow.'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def normalize_url(raw):
    if not isinstance(raw, str) or not raw.strip():
        return ''
    raw = raw.strip()
    if '://' not in raw:
        raw = 'https://' + raw
    try:
        p = urlsplit(raw)
        if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password:
            return ''
        if p.port not in (None, 80 if p.scheme == 'http' else 443):
            return ''
        host = p.hostname.encode('idna').decode().lower().rstrip('.')
        if not re.fullmatch(r'[a-z0-9.-]+', host) or '.' not in host:
            return ''
        return urlunsplit((p.scheme, host, p.path or '/', '', ''))
    except (ValueError, UnicodeError):
        return ''


def domain(url):
    return (urlsplit(url).hostname or '').removeprefix('www.') if url else ''


def public_url(url):
    """Reject non-public destinations; DNS re-resolution remains a deployment risk."""
    clean = normalize_url(url)
    if not clean:
        raise ValueError('invalid_url')
    host = urlsplit(clean).hostname
    addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('non_public_address')
    return clean


def fetch_page(url, expected_domain, max_bytes=400_000, allowed=None):
    """No cookies, proxy env, redirects across domains, or unbounded downloads."""
    with requests.Session() as s:
        s.trust_env = False
        for _ in range(3):
            url = public_url(url)
            if domain(url) != expected_domain:
                raise ValueError('cross_domain_redirect')
            if allowed and not allowed(url):
                raise ValueError('robots_disallowed_redirect')
            with s.get(url, headers={'User-Agent': UA}, timeout=(3, 5),
                       stream=True, allow_redirects=False) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get('Location', ''))
                    continue
                if r.status_code != 200:
                    return r.status_code, '', url
                ct = r.headers.get('Content-Type', '').lower()
                if 'html' not in ct and 'text/plain' not in ct:
                    raise ValueError('unsupported_content_type')
                buf = bytearray()
                deadline = time.monotonic() + 8
                for part in r.iter_content(8192):
                    buf.extend(part)
                    if len(buf) > max_bytes or time.monotonic() > deadline:
                        raise ValueError('response_limit')
                return 200, bytes(buf).decode(r.encoding or 'utf-8', errors='replace'), url
    raise ValueError('redirect_limit')


def parse_html(html, url):
    soup = BeautifulSoup(html, 'html.parser')
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    facts = {}
    links = {}
    for a in soup.select('a[href]'):
        href = normalize_url(urljoin(url, a['href']))
        if not href or domain(href) != domain(url):
            continue
        label = (a.get_text(' ', strip=True) + ' ' + urlsplit(href).path).lower()
        if re.search(r'\b(kontakt\w*|contact\w*)\b', label):
            facts['contact'] = url
            links.setdefault('contact', href)
        if re.search(r'\b(ofert\w*|ogłoszeni\w*|properties|listings|apartments)\b', label):
            facts['listings'] = url
            links.setdefault('listings', href)
    if any(len([x for x in f.select('input,textarea,select')
                    if x.get('type','').lower() not in ('hidden','submit','button','reset')]) >= 2
           for f in soup.select('form')):
        facts['form'] = url
    langs = {x.get('hreflang','').lower().split('-')[0] for x in soup.select('[hreflang]')}
    if len(langs - {'','x-default','x'}) >= 2:
        facts['multilingual'] = url
    return facts, links


def inspect_website(url, fetch=fetch_page):
    if not url:
        return {}, 'no_website', ''
    d = domain(url)
    p = urlsplit(url)
    robots_url = f'{p.scheme}://{p.netloc}/robots.txt'
    facts, contact = {}, ''
    try:
        status, content, robot_final = fetch(robots_url, d, 100_000)
        rp = RobotFileParser()
        if status == 200:
            rp.parse(content.splitlines())
        elif status in (404, 410):
            rp.parse(['User-agent: *', 'Disallow:'])
        else:
            return {}, 'robots_unavailable', ''
        if not rp.can_fetch(UA, url):
            return {}, 'robots_disallowed', ''
        delay = rp.crawl_delay(UA)
        if delay and delay > 3:
            return {}, 'robots_crawl_delay', ''
        if delay:
            time.sleep(delay)
        page_fetch = (lambda u,d: fetch_page(u,d,allowed=lambda target: rp.can_fetch(UA,target))) if fetch is fetch_page else fetch
        status, html, final = page_fetch(url, d)
        if status != 200:
            return {}, f'http_{status}', ''
        # Do not analyze a redirected page if the original robots policy prohibits it.
        if not rp.can_fetch(UA, final):
            return {}, 'robots_disallowed', ''
        facts = {'website': final}
        parsed, links = parse_html(html, final)
        facts.update(parsed)
        contact = links.get('contact', '')
        if contact and contact != final and 'form' not in facts and rp.can_fetch(UA, contact):
            time.sleep(max(0.5, delay or 0))
            try:
                status, html, final2 = page_fetch(contact, d)
                if status == 200 and rp.can_fetch(UA, final2):
                    more, _ = parse_html(html, final2)
                    for k,v in more.items():
                        facts.setdefault(k,v)
                else:
                    return facts, 'partial', contact
            except (requests.RequestException, OSError, ValueError):
                return facts, 'partial', contact
        return facts, 'ok', contact
    except (requests.RequestException, OSError, ValueError):
        return facts, 'unreachable', contact


def parse_discovery(elements, city, mode):
    candidates = []
    for obj in elements:
        tags = obj.get('tags', {})
        if tags.get('office') != 'estate_agent' and tags.get('shop') != 'estate_agent':
            continue
        name = str(tags.get('name','')).strip()
        if not name or obj.get('type') not in ('node','way','relation') or not isinstance(obj.get('id'),int):
            continue
        osm_id = f"{obj['type']}/{obj['id']}"
        website = normalize_url(tags.get('website') or tags.get('contact:website') or '')
        candidates.append({'key': domain(website) or 'osm:' + osm_id,
            'name': name[:180], 'city': CITIES[city][0], 'website': website,
            'source': f'https://www.openstreetmap.org/{osm_id}' if mode == 'live' else 'fixture:' + osm_id})
    # Stable, prefer entries with websites; company-domain is the MVP identity.
    candidates.sort(key=lambda c: (not bool(c['website']), c['key'], c['source']))
    unique = { }
    for c in candidates:
        unique.setdefault(c['key'], c)
    return list(unique.values()), len(candidates)-len(unique)


def discover(city, mode):
    if mode == 'demo':
        elements = json.loads((Path(__file__).parent / 'fixture.json').read_text())['elements']
    elif os.getenv('DISCOVERY_SOURCE') == 'osm_file':
        from .osm_source import discover_osm
        elements = discover_osm(city, CITIES[city][1])
    else:
        bbox = ','.join(map(str,CITIES[city][1]))
        q = f'[out:json][timeout:20];(nwr["office"="estate_agent"]({bbox});nwr["shop"="estate_agent"]({bbox}););out tags;'
        endpoint = os.getenv('OVERPASS_URL','https://overpass-api.de/api/interpreter')
        # Retry once on transient errors only; never silently replace live data with fixtures.
        for attempt in range(2):
            try:
                r = requests.post(endpoint, data={'data': q}, headers={'User-Agent':UA}, timeout=(5,30))
                if r.status_code in (429, 502, 503, 504) and not attempt:
                    time.sleep(3); continue
                r.raise_for_status()
                payload = r.json()
                if payload.get('remark') or not isinstance(payload.get('elements'),list):
                    raise ValueError('incomplete_overpass_response')
                elements = payload['elements']; break
            except (requests.Timeout, requests.ConnectionError):
                if attempt: raise
                time.sleep(3)
    return parse_discovery(elements,city,mode)


def demo_fetch(url, expected_domain, max_bytes=400_000):
    """Network-free HTML fixture, deliberately includes missing and blocked websites."""
    d = domain(url)
    path = urlsplit(url).path
    if path == '/robots.txt':
        return 200, 'User-agent: *\nDisallow: /' if d == 'blocked.example' else 'User-agent: *\nDisallow:', url
    if d == 'alpha.example':
        html = ('<html><head><link hreflang="pl" href="/pl"><link hreflang="en" href="/en"></head>'
                '<body><a href="/oferty">Oferty</a><a href="/kontakt">Kontakt</a>'
                '<form><input name="name"><textarea name="message"></textarea></form></body></html>')
    elif d == 'beta.example':
        html = '<html><a href="/kontakt">Kontakt</a></html>' if path == '/' else '<html>Kontakt</html>'
    else:
        return 503, '', url
    return 200, html, url


def qualify(candidate, mode, ai=False):
    facts,status,contact = inspect_website(candidate['website'], demo_fetch if mode == 'demo' else fetch_page)
    facts['category'] = candidate['source']
    evidence = [{'id':k,'points':points,'description':desc,'url':facts[k]}
                for k,(points,desc) in RULES.items() if k in facts]
    score = sum(x['points'] for x in evidence)
    priority = 'insufficient_data' if 'website' not in facts or status == 'partial' else ('high' if score >= 70 else 'review')
    suggestions = [v for k,v in OPPS.items() if k in facts]
    result = {**candidate, 'score':score,'priority':priority,'website_status':status,
              'contact_page':contact, 'evidence':evidence, 'opportunities':suggestions,
              'ai_status':'disabled', 'analyzed_at':now(), 'mode':mode,
              'attribution': ATTR if mode == 'live' else 'Synthetic demonstration data'}
    if ai and priority != 'insufficient_data' and suggestions and mode == 'live':
        enrich_ai(result)
    elif ai:
        result['ai_status'] = 'skipped_demo_or_insufficient'
    return result


def enrich_ai(result):
    # Send only fixed evidence labels, no raw HTML, company names, URLs or contact details.
    key = os.getenv('OPENAI_API_KEY')
    if not key:
        result['ai_status']='missing_key'; return
    schema = {'type':'object','properties':{'opportunities':{'type':'array','items':{
        'type':'object','properties':{'evidence_id':{'type':'string','enum':list(OPPS)},'hypothesis':{'type':'string'}},
        'required':['evidence_id','hypothesis'],'additionalProperties':False}}},
        'required':['opportunities'],'additionalProperties':False}
    try:
        r = requests.post('https://api.openai.com/v1/responses', headers={'Authorization':f'Bearer {key}'},
            json={'model':os.getenv('OPENAI_MODEL','gpt-4o-mini'),'store':False,'max_output_tokens':400,
                  'instructions':'Suggest at most 3 concise English exploratory automation hypotheses for a real estate agency. Use only supplied evidence IDs. Do not assert unmet demand, personal details, or actual technology use. Use conditional phrasing.',
                  'input':json.dumps([{'id':e['id'],'description':e['description']} for e in result['evidence'] if e['id'] in OPPS]),
                  'text':{'format':{'type':'json_schema','name':'lead_hypotheses','strict':True,'schema':schema}}},timeout=(4,15))
        r.raise_for_status()
        data = r.json()
        text = next(c['text'] for item in data.get('output',[]) for c in item.get('content',[]) if c.get('type') == 'output_text')
        items = json.loads(text)['opportunities']
        allowed = {e['id'] for e in result['evidence']} & OPPS.keys()
        if not isinstance(items,list) or not 1 <= len(items) <= 3 or any(
            x['evidence_id'] not in allowed or not isinstance(x['hypothesis'],str) or not 1 <= len(x['hypothesis']) <= 280 for x in items):
            raise ValueError('invalid_ai_output')
        result['opportunities'] = [f"AI hypothesis [{x['evidence_id']}]: {x['hypothesis']}" for x in items]
        result['ai_status']='ok'
    except (requests.RequestException, ValueError, KeyError, TypeError, StopIteration):
        result['ai_status']='fallback_rules'


class Store:
    def __init__(self,path):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS leads(mode TEXT, key TEXT, first_seen TEXT, last_seen TEXT, analyzed_at TEXT, payload TEXT, PRIMARY KEY(mode,key));
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, mode TEXT, started TEXT, payload TEXT);''')
    def connect(self):
        return sqlite3.connect(self.path,timeout=10)
    def existing(self,mode):
        with self.connect() as c:
            return dict(c.execute('SELECT key,analyzed_at FROM leads WHERE mode=?',(mode,)))
    def touch(self,mode,keys,stamp):
        with self.connect() as c:
            c.executemany('UPDATE leads SET last_seen=? WHERE mode=? AND key=?',[(stamp,mode,k) for k in keys])
    def upsert(self,lead):
        stamp=lead['analyzed_at']
        with self.connect() as c:
            c.execute('''INSERT INTO leads VALUES(?,?,?,?,?,?) ON CONFLICT(mode,key) DO UPDATE SET last_seen=excluded.last_seen, analyzed_at=excluded.analyzed_at, payload=excluded.payload''',
                (lead['mode'],lead['key'],stamp,stamp,stamp,json.dumps(lead,ensure_ascii=False)))
    def leads(self,mode):
        with self.connect() as c:
            rows=c.execute('SELECT payload,first_seen,last_seen FROM leads WHERE mode=?',(mode,)).fetchall()
        return sorted([{**json.loads(p),'first_seen':f,'last_seen':l} for p,f,l in rows],key=lambda x:(x['priority']=='insufficient_data',-x['score'],x['name']))
    def run(self,summary):
        with self.connect() as c:
            c.execute('INSERT INTO runs VALUES(?,?,?,?)',(summary['run_id'],summary['mode'],summary['started_at'],json.dumps(summary)))
    def runs(self,mode):
        with self.connect() as c:
            return [json.loads(p) for (p,) in c.execute('SELECT payload FROM runs WHERE mode=? ORDER BY started DESC,rowid DESC LIMIT 20',(mode,))]


def run_pipeline(store,mode='demo',city='poznan',max_leads=6,refresh_days=7,ai=False):
    s={'run_id':str(uuid.uuid4()),'mode':mode,'city':city,'started_at':now(),'status':'running',
       'discovered':0,'source_duplicates':0,'fresh_skipped':0,'deferred':0,'new':0,'updated':0,'high':0,'review':0,'insufficient_data':0,'errors':0,'ai_fallbacks':0}
    start=time.monotonic()
    try:
        candidates,duplicates=discover(city,mode)
        s.update(discovered=len(candidates)+duplicates,source_duplicates=duplicates)
        existing=store.existing(mode)
        cutoff=(datetime.now(timezone.utc)-timedelta(days=refresh_days)).isoformat(timespec='seconds')
        fresh=[c for c in candidates if c['key'] in existing and refresh_days>0 and existing[c['key']]>cutoff]
        store.touch(mode,[c['key'] for c in fresh],now())
        s['fresh_skipped']=len(fresh)
        fresh_keys={c['key'] for c in fresh}
        pending=[c for c in candidates if c['key'] not in fresh_keys]
        pending.sort(key=lambda c:(c['key'] in existing,existing.get(c['key'],''),not bool(c['website']),c['key']))
        s['deferred']=max(0,len(pending)-max_leads)
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures=[(c,pool.submit(qualify,c,mode,ai)) for c in pending[:max_leads]]
            for c,f in futures:
                try:
                    lead=f.result(); store.upsert(lead)
                    s['updated' if c['key'] in existing else 'new']+=1
                    s[lead['priority']]+=1
                    if lead['website_status'] not in ('ok','no_website'):
                        s['errors']+=1
                        s.setdefault('processing_issues',[]).append({'key':c['key'],'type':lead['website_status']})
                    if lead['ai_status'] in ('fallback_rules','missing_key'): s['ai_fallbacks']+=1
                except Exception as e:
                    s['errors']+=1
                    s.setdefault('processing_issues',[]).append({'key':c['key'],'type':type(e).__name__})
        s['status']='partial' if s['errors'] else 'ok'
    except Exception as e:
        s['status']='failed'; s['error_type']=type(e).__name__
    s['duration_seconds']=round(time.monotonic()-start,2)
    s['finished_at']=now(); store.run(s)
    return s
