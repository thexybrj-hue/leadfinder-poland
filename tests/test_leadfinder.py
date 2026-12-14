import json
from pathlib import Path
from unittest.mock import patch
import requests
import pytest
from fastapi.testclient import TestClient
from leadfinder import core
from leadfinder import app as api

@pytest.fixture
def store(tmp_path):
    return core.Store(tmp_path/'test.sqlite3')

@pytest.fixture
def client(store,monkeypatch):
    monkeypatch.setattr(api,'store',store)
    return TestClient(api.app)

def test_normalize_and_dedup():
    assert core.normalize_url('WWW.Example.com/a?tracking=x#foo')=='https://www.example.com/a'
    assert core.domain('https://www.example.com/')=='example.com'
    for url in ['file:///etc/passwd','http://user:pass@example.com','http://example.com:8080','javascript:alert(1)','http://localhost']:
        assert core.normalize_url(url)==''
    cs,dup=core.discover('poznan','demo')
    assert len(cs)==4 and dup==1
    assert len({c['key'] for c in cs})==4

@pytest.mark.parametrize('address',['127.0.0.1','10.0.0.1','169.254.169.254','192.168.1.1','100.64.0.1'])
def test_private_address_blocked(address):
    with patch('leadfinder.core.socket.getaddrinfo',return_value=[(2,1,6,'',(address,0))]):
        with pytest.raises(ValueError,match='non_public_address'):
            core.public_url('https://example.com/')

def test_score_and_evidence():
    cs,_=core.discover('poznan','demo')
    result={c['key']:core.qualify(c,'demo') for c in cs}
    a=result['alpha.example']; assert a['score']==100 and a['priority']=='high'
    assert sum(e['points'] for e in a['evidence'])==a['score']
    assert result['beta.example']['score']==45 and result['beta.example']['priority']=='review'
    assert result['blocked.example']['priority']=='insufficient_data'
    assert result['blocked.example']['website_status']=='robots_disallowed'
    assert result['osm:node/4']['website_status']=='no_website'

def test_first_and_repeat(store):
    r=core.run_pipeline(store); assert r['new']==4 and r['source_duplicates']==1 and r['status']=='partial'
    second=core.run_pipeline(store); assert second['new']==0 and second['fresh_skipped']==4
    assert len(store.leads('demo'))==4 and len(store.runs('demo'))==2
    third=core.run_pipeline(store,refresh_days=0); assert third['updated']==4 and third['new']==0
    assert len(store.leads('demo'))==4

def test_batch_progress(store):
    assert core.run_pipeline(store,max_leads=2)['deferred']==2
    assert core.run_pipeline(store,max_leads=2)['new']==2
    assert len(store.leads('demo'))==4

def test_live_failure_does_not_fake_data(store):
    with patch('leadfinder.core.requests.post',side_effect=requests.HTTPError('bad')):
        r=core.run_pipeline(store,mode='live')
    assert r['status']=='failed' and not store.leads('live') and r['error_type']=='HTTPError'

def test_live_mocked_source(store):
    fixture=json.loads((Path(core.__file__).parent/'fixture.json').read_text())
    with patch('leadfinder.core.requests.post') as post, patch('leadfinder.core.fetch_page',side_effect=lambda u,d,*args,**kwargs:core.demo_fetch(u,d)):
        post.return_value.json.return_value=fixture; post.return_value.status_code=200
        r=core.run_pipeline(store,mode='live')
        assert 'office' in post.call_args.kwargs['data']['data']
    assert r['new']==4 and store.leads('live')[0]['source'].startswith('https://www.openstreetmap.org/')
    assert not store.leads('demo')

def test_robots_never_fetches_disallowed():
    calls=[]
    def fetch(url,d,*args):
        calls.append(url); return 200,'User-agent: *\nDisallow: /',url
    assert core.inspect_website('https://example.com/',fetch)[1]=='robots_disallowed'
    assert calls==['https://example.com/robots.txt']

def test_one_candidate_failure_does_not_stop(store):
    original=core.qualify
    def fail_one(c,*a):
        if c['key']=='alpha.example': raise RuntimeError('test')
        return original(c,*a)
    with patch('leadfinder.core.qualify',side_effect=fail_one):
        r=core.run_pipeline(store)
    assert r['new']==3 and r['status']=='partial' and len(store.leads('demo'))==3

def test_ai_fallback_and_validation(monkeypatch):
    c=core.discover('poznan','demo')[0][0]; result=core.qualify(c,'demo')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False); core.enrich_ai(result)
    assert result['ai_status']=='missing_key' and result['score']==100
    monkeypatch.setenv('OPENAI_API_KEY','fake-test-key')
    with patch('leadfinder.core.requests.post') as post:
        post.return_value.json.return_value={'output':[{'content':[{'type':'output_text','text':json.dumps({'opportunities':[{'evidence_id':'form','hypothesis':'Explore enquiry triage.'}]})}]}]}
        core.enrich_ai(result)
        assert result['ai_status']=='ok' and result['score']==100
        assert 'Alpha Realty' not in post.call_args.kwargs['json']['input']
    with patch('leadfinder.core.requests.post',side_effect=requests.Timeout):
        core.enrich_ai(result)
        assert result['ai_status']=='fallback_rules' and result['score']==100

def test_http_and_export(client):
    assert client.get('/health').json()=={'status':'ok'}
    assert client.post('/run',json={'max_leads':999}).status_code==422
    r=client.post('/run',json={'mode':'demo'}); assert r.status_code==200 and r.json()['new']==4
    assert len(client.get('/leads').json())==4
    assert len(client.get('/runs').json())==1
    assert client.get('/leads?mode=live').json()==[]
    assert 'Alpha Realty' in client.get('/').text and 'Synthetic' in client.get('/').text
    assert 'Alpha Realty' in client.get('/export.csv').text
    assert api.spreadsheet_safe('=1+1')=="'=1+1"

def test_busy(client):
    api.lock.acquire()
    try: assert client.post('/run',json={}).status_code==409
    finally: api.lock.release()
