#!/usr/bin/env python3
"""Rebuild the Tribune inspection viewer dataset from original county XLSX reports.
No third-party dependencies. Uses existing viewer's inspection and violation keys.
Read all source reports before publishing anything. Does not deploy or modify source files.
"""
import argparse
import collections
import datetime as dt
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
FIELDS = {'sourceDatabase':'Source Database Name','name':'Name','facilityType':'Facility Type',
          'address':'Facility Address','city':'Facility City','zip':'Facility Zip Code',
          'inspectionType':'Inspection Type','county':'Facility County','allYearRound':'All Year Round',
          'inspectionDate':'Inspection Date','complaintDate':'Complaint Date',
          'followupRequired':'Followup Inspection Required','nextInspection':'Next Inspection',
          'enforcement':'Enforcement','releaseDate':'Release Date','reportedCritical':'Num Critical',
          'reportedNonCritical':'Num Non Critical'}
VIOLATION_FIELDS = {'code':'Viol Code','corrected':'Viol Corrected Set','category':'Viol Critical Set',
                    'description':'Viol Description','observations':'Viol Observations','repeat':'Viol Repeat',
                    'section':'Viol Section','correctiveAction':'Viol Corrective Actions'}
REQUIRED = set(FIELDS[k] for k in ('sourceDatabase','name','facilityType','address','city','zip','inspectionType','county','inspectionDate')) | set(VIOLATION_FIELDS.values())
DATE_FIELDS = {'inspectionDate','complaintDate','nextInspection','releaseDate'}

def tidy(v):
    return (v.strip() or None) if isinstance(v,str) else v

def str_js(v):
    if v is None: return ''
    if isinstance(v,bool): return 'true' if v else 'false'
    return str(v)

def key_part(v):
    return re.sub(r'\s+',' ',str_js(v).strip()).upper()

def inspection_key(o):
    return '|'.join(key_part(o[k]) for k in ('name','address','city','facilityType','inspectionDate','inspectionType'))

def violation_key(v):
    return '|'.join(key_part(v[k]) for k in ('code','description','observations','correctiveAction'))

def facility_key(o):
    return tuple(str_js(o[k]).strip().lower() for k in ('name','address','city'))

def parse_date(v, epoch):
    if v is None: return None
    s=str_js(v).strip()
    if isinstance(v,(int,float)) and not isinstance(v,bool) or (re.fullmatch(r'\d+(?:\.\d+)?',s) and float(s)>20000):
        return (epoch + dt.timedelta(days=math.floor(float(s)))).isoformat()
    if re.fullmatch(r'\d{1,2}/\d{1,2}/\d{2,4}',s):
        m,d,y=map(int,s.split('/')); return dt.date(y+2000 if y<100 else y,m,d).isoformat()
    return dt.date.fromisoformat(s[:10]).isoformat() if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T.*)?',s) else (_ for _ in ()).throw(ValueError(f'Unrecognized date {s!r}'))

def node_text(node):
    return ''.join(n.text or '' for n in node.iter(NS+'t'))

def read_rows(z,sheet,shared):
    for row in ET.fromstring(z.read(sheet)).iter(NS+'row'):
        data={}
        for c in row.findall(NS+'c'):
            col=re.match(r'[A-Z]+',c.attrib['r']).group()
            t=c.attrib.get('t'); raw=c.findtext(NS+'v'); v=None
            if t=='inlineStr': v=node_text(c)
            elif raw is not None:
                if t=='s': v=shared[int(raw)]
                elif t=='b': v=raw=='1'
                elif t in ('str','d'): v=raw
                elif t=='e': raise ValueError(f'Excel cell error at {c.attrib["r"]}: {raw}')
                else:
                    try:
                        v=float(raw); v=int(v) if v.is_integer() else v
                    except ValueError: v=raw
            data[col]=v
        yield int(row.get('r','0')),data

def parse_workbook(path):
    items=[]; optional_missing=set(); tables=0
    with ZipFile(io.BytesIO(path.read_bytes())) as z:
        if len(z.infolist())>10000 or len(set(z.namelist()))!=len(z.infolist()): raise ValueError('Invalid ZIP directory')
        if sum(x.file_size for x in z.infolist())>200*1024*1024: raise ValueError('Uncompressed workbook exceeds 200 MB safety limit')
        shared=[node_text(si) for si in ET.fromstring(z.read('xl/sharedStrings.xml')).findall(NS+'si')] if 'xl/sharedStrings.xml' in z.namelist() else []
        workbook=ET.fromstring(z.read('xl/workbook.xml')); props=workbook.find(NS+'workbookPr')
        epoch=dt.date(1904,1,1) if props is not None and props.get('date1904') in ('1','true') else dt.date(1899,12,30)
        sheets=sorted((n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)),key=lambda n:int(re.search(r'(\d+)\.xml$',n).group(1)))
        for sheet in sheets:
            rows=iter(read_rows(z,sheet,shared)); header=None
            for num,row in rows:
                h={str_js(v).strip():c for c,v in row.items() if tidy(v) is not None}
                if {'Source Database Name','Name','Inspection Date'} <= h.keys(): header=h; break
            if header is None: continue
            tables+=1; missing=REQUIRED-header.keys()
            if missing: raise ValueError(f'{path.name}: missing required columns: {sorted(missing)}')
            optional_missing.update(set(FIELDS.values())-header.keys())
            for num,row in rows:
                get=lambda h: tidy(row.get(header.get(h)))
                name,date=get('Name'),get('Inspection Date')
                if name is None and date is None: continue
                if name is None or date is None: raise ValueError(f'{path.name} row {num}: incomplete inspection identity')
                try:
                    item={k:parse_date(get(h),epoch) if k in DATE_FIELDS else get(h) for k,h in FIELDS.items()}
                    if not all(item[k] for k in ('name','facilityType','inspectionDate','inspectionType')): raise ValueError('missing inspection key fields')
                except Exception as e: raise ValueError(f'{path.name} row {num}: {e}') from e
                if key_part(item['county'])!='LA CROSSE' or key_part(item['sourceDatabase'])!='LA CROSSE EHS LIVE': raise ValueError(f'{path.name} row {num}: unrecognized county or source database')
                item['id']=inspection_key(item); v={k:get(h) for k,h in VIOLATION_FIELDS.items()}
                item['violations']=[v] if any(v.values()) else []
                items.append((item,{'file':path.name,'sheet':sheet,'row':num}))
    if not items: raise ValueError(f'{path.name}: no inspection table found')
    return items,sorted(optional_missing),tables

def summarize(items):
    dates=sorted(x['inspectionDate'] for x in items)
    months=sorted({d[:7] for d in dates}); recent=months[-12:]
    return {'inspections':len(items),'facilities':len({facility_key(x) for x in items}),
            'violations':sum(len(x['violations']) for x in items),'first_date':dates[0] if dates else None,
            'last_date':dates[-1] if dates else None,'months':len(months),'facility_types':len({x['facilityType'] for x in items}),
            'default_start':recent[0]+'-01' if recent else None,'default_end':dates[-1] if dates else None,
            'default_inspections':sum(x['inspectionDate'][:7] in recent for x in items),
            'by_month':dict(sorted(collections.Counter(x['inspectionDate'][:7] for x in items).items()))}

def build(paths):
    inspections={}; keys={}; provenance={}; file_results=[]; conflicts=[]; v_conflicts=[]; hashes=set()
    for path in paths:
        sha=hashlib.sha256(path.read_bytes()).hexdigest()
        if sha in hashes:
            file_results.append({'file':path.name,'sha256':sha,'skipped_identical_file':True}); continue
        hashes.add(sha); rows,optional,tables=parse_workbook(path)
        report={'file':path.name,'sha256':sha,'source_rows':len(rows),'tables':tables,'first_date':min(x[0]['inspectionDate'] for x in rows), 'last_date':max(x[0]['inspectionDate'] for x in rows),'missing_optional_columns':optional,'new_inspections':0,'new_violations':0,'duplicate_rows':0,'no_violation_rows_for_existing_inspection':0}
        for item,source in rows:
            k=item['id']; new=k not in inspections
            if new:
                inspections[k]={**item,'violations':[]}; keys[k]={}; provenance[k]={'inspection_sources':[],'violations':{}}; report['new_inspections']+=1
            else:
                dest=inspections[k]
                # First source wins, as in the original HTML. Log substantive nonblank disagreements.
                fields={f:[dest[f],item[f]] for f in FIELDS if dest[f] is not None and item[f] is not None and key_part(dest[f])!=key_part(item[f])}
                if fields: conflicts.append({'id':k,'source':source,'fields':fields})
            provenance[k]['inspection_sources'].append(source)
            if not item['violations']:
                if not new:
                    if not inspections[k]['violations']: report['duplicate_rows']+=1
                    else: report['no_violation_rows_for_existing_inspection']+=1
                continue
            v=item['violations'][0]; sig=violation_key(v)
            if sig in keys[k]:
                report['duplicate_rows']+=1
                old=keys[k][sig]; diff={f:[old[f],v[f]] for f in VIOLATION_FIELDS if key_part(old[f])!=key_part(v[f])}
                if diff: v_conflicts.append({'id':k,'violation_key':sig,'source':source,'fields':diff})
            else:
                keys[k][sig]=v; inspections[k]['violations'].append(v); report['new_violations']+=1
            provenance[k]['violations'].setdefault(sig,[]).append(source)
        file_results.append(report)
    data={'meta':{'title':'La Crosse County restaurant inspections','schemaVersion':2,'sourceFiles':[p.name for p in paths],'lastUpdated':dt.date.today().isoformat(),'sourceRowCount':sum(r.get('source_rows',0) for r in file_results)},'inspections':list(inspections.values())}
    audit={'summary':summarize(data['inspections']),'files':file_results,'inspection_field_conflicts':conflicts,'duplicate_violation_field_conflicts':v_conflicts}
    return data,audit,provenance

def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as f:
        json.dump(value,f,ensure_ascii=False,separators=(',',':')); f.write('\n'); name=f.name
    os.replace(name,path)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--reports',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--audit',type=Path,required=True); p.add_argument('--provenance',type=Path); p.add_argument('--order',type=Path,help='Optional JSON array of source filenames in preferred precedence order. New reports follow in alphabetical order.')
    args=p.parse_args(); paths=sorted(args.reports.glob('*.xlsx'),key=lambda x:x.name.casefold());
    if not paths: p.error('No .xlsx reports found')
    if args.order:
        order=json.loads(args.order.read_text()); rank={n:i for i,n in enumerate(order)}; paths.sort(key=lambda x:(rank.get(x.name,len(rank)),x.name.casefold()))
    data,audit,provenance=build(paths)
    write_json(args.audit,audit)
    if args.provenance: write_json(args.provenance,provenance)
    write_json(args.output,data)
    print(json.dumps(audit['summary'],indent=2))
    print(f"Source files: {len(paths)}; inspection field conflict rows: {len(audit['inspection_field_conflicts'])}; duplicate violation field conflict rows: {len(audit['duplicate_violation_field_conflicts'])}")

if __name__=='__main__': main()
