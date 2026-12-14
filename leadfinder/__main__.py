import argparse
import json
import os
from .core import Store, run_pipeline, CITIES

p=argparse.ArgumentParser(description='Run the lead discovery pipeline locally')
p.add_argument('--mode',choices=['demo','live'],default='demo')
p.add_argument('--city',choices=CITIES,default='poznan')
p.add_argument('--max-leads',type=int,choices=range(1,13),default=6)
p.add_argument('--refresh-days',type=int,choices=range(0,91),default=7)
p.add_argument('--ai',action='store_true')
p.add_argument('--db',default=os.getenv('DB_PATH','data/leads.sqlite3'))
a=p.parse_args()
s=run_pipeline(Store(a.db),a.mode,a.city,a.max_leads,a.refresh_days,a.ai)
print(json.dumps(s,ensure_ascii=False,indent=2))
raise SystemExit(1 if s['status']=='failed' else 0)
