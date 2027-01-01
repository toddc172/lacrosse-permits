#!/usr/bin/env python3
"""Private KV -> validated, static Pages publication. No raw workbook in Git or site."""
from __future__ import annotations
import argparse
import base64
from dataclasses import dataclass
import datetime as dt
import hashlib
import gzip
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from urllib.request import Request, build_opener
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent))
from cloudflare_client import Cloudflare, MAX_VALUE, NoRedirect, ServiceError, json_bytes
from build_inspections import build, inspection_key, violation_key, summarize

MAX_SOURCE = 8 * 1024 * 1024
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_FILES = 500
STATE = 'state:current'
STATUS = 'control:status'
EXCLUDED = 'control:excluded'
MEDIA = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
HEX = re.compile(r'[0-9a-f]{64}')
WRANGLER = '4.159.0'  # Existing permits publisher pin.
BASELINE = ROOT / 'baseline.json'
VIEWER = ROOT / 'web/index.html'
PUBLIC_FIELDS = ('id','name','facilityType','address','city','zip','inspectionType','inspectionDate','enforcement','followupRequired')
PUBLIC_VIOLATIONS = ('code','corrected','category','description','observations','repeat','correctiveAction')


def sha(raw): return hashlib.sha256(raw).hexdigest()
def fingerprint(value): return sha(json_bytes(value))
def baseline_fingerprint(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode())


def utc(value):
    try:
        d = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        if d.tzinfo is None: raise ValueError()
        return d.astimezone(dt.timezone.utc)
    except (AttributeError, TypeError, ValueError):
        raise ServiceError('invalid_upload_timestamp') from None


def metadata(item):
    m = item.get('metadata') if isinstance(item, dict) else None
    if not isinstance(m, dict) or set(m) != {'schema_version','id','name','bytes','sha256','uploaded_at','media_type'} or m['schema_version'] != 1:
        raise ServiceError('invalid_upload_metadata')
    ident, name, digest = m['id'], m['name'], m['sha256']
    if not all(isinstance(v,str) for v in (ident,name,digest)) or not HEX.fullmatch(ident) or not HEX.fullmatch(digest) or item.get('name') != 'uploads/'+ident:
        raise ServiceError('invalid_upload_identity')
    if (not name.lower().endswith('.xlsx') or name.startswith('.') or len(name.encode()) > 220 or name != unicodedata.normalize('NFC',name).strip() or re.search(r'[/\\\x00-\x1f\x7f]',name)):
        raise ServiceError('invalid_upload_filename')
    if m['media_type'] != MEDIA or type(m['bytes']) is not int or not 0 < m['bytes'] <= MAX_SOURCE or sha((name+'\n'+digest).encode()) != ident:
        raise ServiceError('invalid_upload_contract')
    utc(m['uploaded_at'])
    return m.copy()


@dataclass(frozen=True)
class Report:
    name: str
    raw: bytes
    def read_bytes(self): return self.raw


class ReportRejected(ServiceError):
    def __init__(self, ident, code):
        self.ident=ident
        super().__init__(code)


def read_state(api, baseline):
    s = api.get_json(STATE)
    if s is None: return {'schema_version':1,'accepted':[], 'data_sha256':None,'html_sha256':None,'summary':None}
    if not isinstance(s,dict) or set(s) != {'schema_version','accepted','data_sha256','html_sha256','summary'} or s['schema_version'] != 1 or not isinstance(s['accepted'],list):
        raise ServiceError('invalid_private_state')
    for m in s['accepted']:
        if not isinstance(m,dict): raise ServiceError('invalid_private_state')
        metadata({'name':'uploads/'+str(m.get('id','')),'metadata':m})
    ids=[m['id'] for m in s['accepted']]
    if len(set(ids))!=len(ids) or ids[:len(baseline['files'])]!=[m['id'] for m in baseline['files']] or not all(isinstance(s[k],str) and HEX.fullmatch(s[k]) for k in ('data_sha256','html_sha256')) or not isinstance(s['summary'],dict):
        raise ServiceError('invalid_private_state')
    return s


def read_exclusions(api, protected):
    raw=api.get_json(EXCLUDED)
    if raw is None: return set()
    if not isinstance(raw,dict) or set(raw)!={'schema_version','ids'} or raw['schema_version']!=1 or not isinstance(raw['ids'],list) or any(not isinstance(i,str) or not HEX.fullmatch(i) for i in raw['ids']):
        raise ServiceError('invalid_editor_exclusion_list')
    ids=set(raw['ids'])
    if ids & protected: raise ServiceError('cannot_exclude_published_or_baseline_source')
    return ids


def status(api, previous, uploaded, now, *, rejected=None, excluded=(), note=None, reports=None):
    accepted={m['id'] for m in previous['accepted']}
    files={i:{'state':'published','message':'Included in the verified publication.'} for i in accepted}
    for i in uploaded:
        if i not in accepted:
            files[i]={'state':'stored','message':note or 'Queued for the next publishing run.'}
    for i in excluded:
        if i in uploaded: files[i]={'state':'excluded','message':'Excluded by the editor; original retained.'}
    for i,reason in (rejected or {}).items(): files[i]={'state':'rejected','message':reason}
    for i,r in (reports or {}).items():
        if i in accepted:
            files[i]['message']=('Identical workbook already included; no records added.' if r.get('skipped_identical_file') else f"Validated: {r['new_inspections']:,} new inspections, {r['new_violations']:,} new violations; {r['duplicate_rows']:,} duplicate rows skipped in source order.")
    api.put_json(STATUS, {'schema_version':1,'publishing_connected':bool(accepted),'last_run':now,'summary':previous['summary'],'files':files})


def public_data(data, accepted):
    # Publish only fields actually used in the existing public reader, plus stable IDs.
    # All original workbook columns remain recoverable from private source files.
    result={'meta':{'title':'La Crosse County restaurant inspections','schemaVersion':2,'lastUpdated':max(utc(m['uploaded_at']).date().isoformat() for m in accepted)},'inspections':[]}
    seen=set()
    for i in data['inspections']:
        if i['id']!=inspection_key(i) or i['id'] in seen or not isinstance(i['name'],str): raise ServiceError('invalid_public_inspection_identity')
        seen.add(i['id']); sigs=set()
        row={k:i[k] for k in PUBLIC_FIELDS}; row['violations']=[]
        for v in i['violations']:
            sig=violation_key(v)
            if sig in sigs: raise ServiceError('duplicate_public_violation')
            sigs.add(sig); row['violations'].append({k:v[k] for k in PUBLIC_VIOLATIONS})
        result['inspections'].append(row)
    if len(json_bytes(result))>MAX_VALUE: raise ServiceError('public_dataset_capacity_review_required')
    return result


def write_site(folder, data, html_path=VIEWER):
    folder=Path(folder)
    if any(folder.iterdir()): raise ServiceError('site_directory_must_be_empty')
    html=Path(html_path).read_text(encoding='utf-8')
    scripts=re.findall(r'<script>([\s\S]*?)</script>',html)
    if len(scripts)!=1 or re.search(r'<script[^>]+src=',html,re.I) or 'Newsroom updater' in html:
        raise ServiceError('unexpected_public_viewer')
    script_hash=base64.b64encode(hashlib.sha256(scripts[0].encode()).digest()).decode()
    headers=("/*\n  Content-Security-Policy: default-src 'none'; script-src 'sha256-"+script_hash+"'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; font-src 'self'; base-uri 'none'; form-action 'none'; object-src 'none'; frame-ancestors 'self' https://lacrossetribune.com https://*.lacrossetribune.com https://admin-chicago2.bloxcms.com\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n  Permissions-Policy: camera=(), microphone=(), geolocation=()\n  Cache-Control: no-cache\n\n/inspections.json\n  Cache-Control: no-store\n")
    (folder/'index.html').write_bytes(html.encode())
    (folder/'inspections.json').write_bytes(json_bytes(data))
    (folder/'_headers').write_text(headers,encoding='utf-8')


class Pages:
    """Same direct-upload/Wrangler pattern as permits; distinct Pages project."""
    def __init__(self,api,project_name):
        self.api,self.project_name=api,project_name
    def publish(self,folder):
        p=self.api.project(self.project_name)
        env=dict(os.environ,CLOUDFLARE_API_TOKEN=self.api.token,CLOUDFLARE_ACCOUNT_ID=self.api.account,CI='true',WRANGLER_SEND_METRICS='false')
        try:
            proc=subprocess.run(['npx','--yes','wrangler@'+WRANGLER,'pages','deploy',str(folder),'--project-name',p['name'],'--branch',p['branch'],'--commit-dirty=true'],cwd=folder,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=360,check=False)
        except (OSError,subprocess.TimeoutExpired): raise ServiceError('pages_deployment_unavailable') from None
        if proc.returncode: raise ServiceError('pages_deployment_failed')
        self.verify(folder)
    def verify(self,folder):
        p=self.api.project(self.project_name); host=p['hostname']
        if not re.fullmatch(r'[a-z0-9-]+\.pages\.dev',host): raise ServiceError('invalid_public_hostname')
        opener=build_opener(NoRedirect())
        for attempt in range(6):
            try:
                for name,path in [('index.html','/'),('inspections.json','/inspections.json')]:
                    expected=(folder/name).read_bytes()
                    req=Request('https://'+host+path+'?publish='+sha(expected),headers={'Cache-Control':'no-cache','Accept-Encoding':'identity','User-Agent':'LaCrosseTribune-Inspections/1.0'})
                    with opener.open(req,timeout=25) as r:
                        encoding=r.headers.get('Content-Encoding','identity').strip().lower()
                        actual=r.read(MAX_VALUE+1)
                        if len(actual)>MAX_VALUE: raise ServiceError('public_response_capacity')
                        if encoding=='gzip':
                            with gzip.GzipFile(fileobj=io.BytesIO(actual)) as gz: actual=gz.read(MAX_VALUE+1)
                        elif encoding not in ('','identity'): raise ServiceError('unexpected_public_encoding')
                        if len(actual)>MAX_VALUE: raise ServiceError('public_response_capacity')
                    if actual!=expected: raise ServiceError('public_content_mismatch')
                print('Production viewer and JSON verification passed.',flush=True); return
            except (OSError,EOFError,HTTPError,URLError,ServiceError):
                if attempt<5: time.sleep(min(30,5*2**attempt))
        raise ServiceError('pages_production_verification_failed')


def synchronize(api,pages,*,now=None,baseline=None,viewer=VIEWER):
    now=now or dt.datetime.now(dt.timezone.utc).isoformat(); clock=utc(now)
    baseline=baseline or json.loads(BASELINE.read_text())
    previous=read_state(api,baseline)
    old={m['id']:m for m in previous['accepted']}; base={m['id']:m for m in baseline['files']}
    uploaded={}
    for item in api.list_uploads():
        m=metadata(item); ident=m['id']
        if utc(m['uploaded_at'])>clock: raise ServiceError('source_timestamp_in_future')
        if ident in uploaded and uploaded[ident]!=m: raise ServiceError('inconsistent_upload_listing')
        uploaded[ident]=m
    for ident,m in old.items():
        if ident in uploaded and {k:v for k,v in uploaded[ident].items() if k!='uploaded_at'}!={k:v for k,v in m.items() if k!='uploaded_at'}:
            raise ServiceError('immutable_source_metadata_changed')
    # Eventual KV list consistency must never cause accepted sources to disappear.
    wanted={**uploaded,**old}
    excluded=read_exclusions(api,set(old)|set(base))
    missing=set(base)-wanted.keys()
    if missing:
        status(api,previous,uploaded,now,excluded=excluded,note=f'Waiting for all 18 verified historical workbooks ({len(missing)} missing).')
        print(f'Initial archive not complete: {len(missing)} required workbooks missing.',flush=True)
        raise ServiceError('baseline_uploads_missing')
    for ident,m in base.items():
        if any(wanted[ident][k]!=v for k,v in m.items()): raise ServiceError('baseline_metadata_mismatch')
    if previous['accepted']:
        order=list(old)
    else:
        order=list(base)
    order+=sorted(set(wanted)-set(order)-excluded,key=lambda i:(utc(wanted[i]['uploaded_at']),i))
    if len(order)>MAX_FILES or sum(wanted[i]['bytes'] for i in order)>MAX_ARCHIVE: raise ServiceError('archive_capacity_review_required')
    if any((clock-utc(wanted[i]['uploaded_at'])).total_seconds()<90 for i in order if i not in old):
        status(api,previous,uploaded,now,excluded=excluded,note='Recent upload is settling. Run again after 90 seconds.')
        raise ServiceError('recent_upload_pending')
    by_name={}; reports=[]; source_for={}
    try:
        for ident in order:
            m=wanted[ident]; n=m['name'].casefold()
            if n in by_name and by_name[n]!=m['sha256']:
                raise ReportRejected(ident,'changed_filename_editor_review_required')
            by_name[n]=m['sha256']; source_for[m['name']]=ident
            raw=api.get_value('uploads/'+ident,limit=MAX_SOURCE)
            if len(raw)!=m['bytes'] or sha(raw)!=m['sha256']: raise ServiceError('source_content_hash_mismatch')
            reports.append(Report(m['name'],raw))
        # Rebuild the immutable historical seed before accepting newer files.
        initial,audit0,_=build(reports[:len(base)])
        if audit0['summary']!=baseline['summary'] or baseline_fingerprint(initial['inspections'])!=baseline['record_digest']:
            raise ServiceError('baseline_reconciliation_failed')
        # Attribute invalid workbook to its private upload without leaking source data in logs.
        from build_inspections import parse_workbook
        for ident,r in zip(order[len(base):],reports[len(base):]):
            try: parse_workbook(r)
            except Exception: raise ReportRejected(ident,'workbook_validation_failed') from None
        data,audit,_=build(reports) if len(reports)>len(base) else (initial,audit0,None)
        for k in ('inspection_field_conflicts','duplicate_violation_field_conflicts'):
            for c in audit[k]:
                if baseline_fingerprint([k,c]) not in baseline['known_conflicts']:
                    raise ReportRejected(source_for[c['source']['file']],'overlapping_record_conflict_editor_review_required')
        accepted=[wanted[i] for i in order]
        projected=public_data(data,accepted)
        summary=audit['summary']
        if previous['summary'] and any(summary[k]<previous['summary'][k] for k in ('inspections','facilities','violations')):
            raise ServiceError('historical_record_count_decreased')
        # Reconstruct the exact previously published snapshot to prevent unintended
        # history edits from a parser change or a missing source.
        if old:
            old_data=initial if len(old)==len(base) else (data if len(old)==len(order) else build(reports[:len(old)])[0])
            if sha(json_bytes(public_data(old_data,previous['accepted'])))!=previous['data_sha256']:
                raise ServiceError('previous_public_snapshot_did_not_reconcile')
    except ReportRejected as e:
        reasons={'changed_filename_editor_review_required':'A different workbook with this filename already exists. Editor review required.', 'workbook_validation_failed':'Workbook could not be validated. Check the report format and GitHub import log.', 'overlapping_record_conflict_editor_review_required':'Overlapping inspections disagree with already accepted report fields. Editor review required.'}
        status(api,previous,uploaded,now,rejected={e.ident:reasons[e.code]+' No new publication was made.'},excluded=excluded,note='Held for editor review of another report.')
        print(f'Rejected upload ID {e.ident}: {e.code}',flush=True)
        raise
    with tempfile.TemporaryDirectory(prefix='inspections-site-') as temp:
        folder=Path(temp); write_site(folder,projected,viewer)
        state={'schema_version':1,'accepted':accepted,'data_sha256':sha((folder/'inspections.json').read_bytes()),'html_sha256':sha((folder/'index.html').read_bytes()),'summary':summary}
        try:
            if state['data_sha256']==previous['data_sha256'] and state['html_sha256']==previous['html_sha256']:
                pages.verify(folder)
            else:
                pages.publish(folder)
        except Exception:
            status(api,previous,uploaded,now,excluded=excluded,note='Publication not verified. Retry the workflow; no new source marked published.')
            raise
    api.put_json(STATE,state)
    status(api,state,uploaded,now,excluded=excluded,reports=dict(zip(order,audit['files'])))
    print(f"Verified publication: {summary['inspections']:,} inspections; {summary['facilities']:,} facilities; {summary['violations']:,} violations; {len(order)} source files.",flush=True)
    return state


def main():
    try:
        if os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('INSPECTIONS_PUBLIC_REPOSITORY')!='true': raise ServiceError('run_only_in_the_public_repository_workflow')
        account=os.environ.get('CLOUDFLARE_ACCOUNT_ID',''); namespace=os.environ.get('INSPECTIONS_KV_NAMESPACE_ID',''); project=os.environ.get('INSPECTIONS_PAGES_PROJECT','')
        # Explicit separation from both production systems, even if copied variables are wrong.
        if not namespace or namespace in {os.environ.get('PERMITS_KV_NAMESPACE_ID',''),os.environ.get('TRANSFERS_KV_NAMESPACE_ID','')}: raise ServiceError('restaurant_namespace_must_be_distinct')
        if not project or project==os.environ.get('PERMITS_PAGES_PROJECT',''): raise ServiceError('restaurant_pages_project_must_be_distinct')
        api=Cloudflare(account,namespace,os.environ.get('CLOUDFLARE_API_TOKEN',''))
        synchronize(api,Pages(api,project))
        return 0
    except ServiceError as e:
        print('Inspection import stopped: '+e.code,file=sys.stderr); return 1
    except Exception:
        print('Inspection import stopped: unexpected error (private source details suppressed).',file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())
