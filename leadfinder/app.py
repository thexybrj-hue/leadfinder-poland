"""Local-only FastAPI dashboard and orchestration endpoint."""
import csv
import html
import io
import json
import os
import threading
from typing import Literal
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from .core import Store, run_pipeline, CITIES

app = FastAPI(title='LeadFinder | Poland', version='1.0.0')
store = Store(os.getenv('DB_PATH','data/leads.sqlite3'))
lock = threading.Lock()
Mode = Literal['demo','live']

class RunConfig(BaseModel):
    mode: Mode = 'demo'
    city: Literal['poznan','wroclaw','warsaw'] = 'poznan'
    max_leads: int = Field(default=6, ge=1, le=12)
    refresh_days: int = Field(default=7, ge=0, le=90)
    ai: bool = False

@app.get('/health')
def health():
    return {'status':'ok'}

@app.post('/run')
def run(config: RunConfig):
    if not lock.acquire(blocking=False):
        raise HTTPException(409,'Another run is in progress')
    try:
        return run_pipeline(store,**config.model_dump())
    finally:
        lock.release()

@app.get('/leads')
def leads(mode: Mode='demo'):
    return store.leads(mode)

@app.get('/runs')
def runs(mode: Mode='demo'):
    return store.runs(mode)


def spreadsheet_safe(value):
    s=str(value)
    return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s

@app.get('/export.csv')
def export(mode: Mode='demo'):
    fields=['name','city','website','contact_page','score','priority','website_status','source','evidence','opportunities','ai_status','analyzed_at','first_seen','last_seen','attribution']
    buf=io.StringIO(); w=csv.writer(buf); w.writerow(fields)
    for lead in store.leads(mode):
        w.writerow([spreadsheet_safe(json.dumps(lead[k],ensure_ascii=False) if isinstance(lead[k],list) else lead[k]) for k in fields])
    return Response('\ufeff'+buf.getvalue(),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="leads-{mode}.csv"'})


def esc(x): return html.escape(str(x),quote=True)

def link(url, label):
    if url.startswith(('https://','http://')):
        return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)}</a>'
    return esc(label)

@app.get('/',response_class=HTMLResponse)
def dashboard(mode: Mode='demo'):
    leads=store.leads(mode); runs=store.runs(mode); last=runs[0] if runs else {}
    counts={k:sum(l['priority']==k for l in leads) for k in ('high','review','insufficient_data')}
    rows=[]
    for l in leads:
        evidence=''.join(f'<li>{esc(e["description"])} (+{e["points"]}) · {link(e["url"],"source")}</li>' for e in l['evidence'])
        opp=''.join(f'<li>{esc(o)}</li>' for o in l['opportunities']) or '<li>Not enough evidence for a hypothesis.</li>'
        rows.append(f'''<tr><td><strong>{esc(l['name'])}</strong><small>{esc(l['city'])} · {link(l['source'],'Discovery source')}</small>{link(l['website'],'Website') if l['website'] else 'No website'} · {link(l['contact_page'],'Contact page') if l['contact_page'] else 'No contact link found'}</td>
<td><span class="score">{l['score']}</span><small>{esc(l['priority'].replace('_',' '))}</small></td><td>{esc(l['website_status'])}<small>{esc(l['analyzed_at'])}</small></td><td><details><summary>{len(l['evidence'])} signals · see evidence</summary><ul>{evidence}</ul></details></td><td><ul>{opp}</ul><small>AI: {esc(l['ai_status'])}</small></td></tr>''')
    stats=''.join(f'<div class="metric"><span>{esc(k)}</span><b>{esc(v)}</b></div>' for k,v in [('Stored companies',len(leads)),('High priority',counts['high']),('Review',counts['review']),('Insufficient data',counts['insufficient_data'])])
    history=''.join(f'<tr><td>{esc(r["started_at"])}</td><td>{esc(r["city"])}</td><td>{esc(r["status"])}</td><td>{r["discovered"]}</td><td>{r["source_duplicates"]}</td><td>{r["new"]}</td><td>{r["updated"]}</td><td>{r["fresh_skipped"]}</td><td>{r["errors"]}</td></tr>' for r in runs)
    note='Synthetic companies and local HTML fixtures; no real businesses.' if mode=='demo' else 'Public business data; fit scores are signals, not verified buying intent.'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>LeadFinder | Poland</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f2f5f8;color:#14263a;font:15px system-ui,sans-serif}}main{{max-width:1280px;margin:auto;padding:32px}}h1{{font-size:36px;margin:6px 0}}h2{{margin:30px 0 12px}}.top{{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}}.eyebrow{{letter-spacing:2px;color:#516b83;font-size:12px;font-weight:700}}.tabs a,.button{{display:inline-block;padding:10px 15px;border:1px solid #bacbd8;border-radius:8px;margin:3px;text-decoration:none;color:#194568;background:white}}.tabs .active{{background:#163b56;color:white}}.metrics{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin:20px 0}}.metric{{background:white;border:1px solid #dce5ed;border-radius:12px;padding:20px}}.metric span,small{{display:block;color:#546a7b;font-size:12px;margin:6px 0}}.metric b{{display:block;font-size:32px;color:#17665b}}.panel{{background:white;border:1px solid #dce5ed;border-radius:12px;padding:14px;overflow:auto}}table{{border-collapse:collapse;width:100%;text-align:left}}th,td{{padding:13px;border-bottom:1px solid #e1e9ef;vertical-align:top}}th{{font-size:12px;text-transform:uppercase;letter-spacing:.5px;background:#edf3f7}}td ul{{margin:0;padding-left:17px}}li{{margin:4px 0}}.score{{font-size:25px;font-weight:bold;color:#17665b}}a{{color:#17665b}}summary{{cursor:pointer}}footer{{color:#546a7b;margin-top:24px;font-size:12px}}.notice{{padding:12px 16px;background:#e6edf3;border-radius:8px}}@media(max-width:600px){{main{{padding:14px}}}}
</style></head><body><main><div class="top"><div><div class="eyebrow">B2B PROSPECT DISCOVERY · POLAND</div><h1>LeadFinder</h1><p>Evidence-based qualification for AI automation services</p></div><div class="tabs"><a class="{'active' if mode=='demo' else ''}" href="/?mode=demo">Demo</a><a class="{'active' if mode=='live' else ''}" href="/?mode=live">Live</a><a href="/docs">API</a></div></div><div class="notice"><strong>{esc(mode.upper())} MODE</strong> · {esc(note)}</div><div class="metrics">{stats}</div><div class="top"><h2>Prospect shortlist</h2><a class="button" href="/export.csv?mode={mode}">Export CSV</a></div><p>Score: 0–100 observed fit. Missing evidence is not proof of missing automation.</p><div class="panel"><table><thead><tr><th>Company</th><th>Score / priority</th><th>Website status</th><th>Evidence</th><th>Automation hypotheses</th></tr></thead><tbody>{''.join(rows) or '<tr><td colspan="5">No data yet. Execute the n8n workflow or POST /run.</td></tr>'}</tbody></table></div><h2>Run history</h2><p>Latest: {esc(last.get('status','not run'))} · duration {esc(last.get('duration_seconds','—'))} s · deferred {esc(last.get('deferred','—'))}</p><div class="panel"><table><thead><tr><th>Started UTC</th><th>City</th><th>Status</th><th>Discovered</th><th>Duplicates</th><th>New</th><th>Updated</th><th>Skipped fresh</th><th>Errors</th></tr></thead><tbody>{history}</tbody></table></div><footer>Live source: <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> · ODbL. Demo data is fictitious. No outreach is performed. Local MVP only.</footer></main></body></html>'''
