import copy
import datetime as dt
import io
import json
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from publish_inspections import (Report, build, baseline_fingerprint, sha, MEDIA, STATE, STATUS, EXCLUDED, synchronize, ServiceError, ReportRejected, metadata, public_data, VIEWER)
from build_inspections import FIELDS, VIOLATION_FIELDS, inspection_key

NOW='2027-01-01T20:00:00+00:00'
THEN='2026-12-31T20:00:00+00:00'
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'

def workbook(date='2026-01-02',itype='Routine',facility='Food',observations='Test observation',followup='No',name='Synthetic Test Facility',code='1',extra_rows=()):
    fields=list(FIELDS.values())+list(VIOLATION_FIELDS.values())
    values={'Source Database Name':'La Crosse EHS Live','Name':name,'Facility Type':facility,'Facility Address':'1 Test Street','Facility City':'LA CROSSE','Facility Zip Code':'54601','Inspection Type':itype,'Facility County':'LA CROSSE','Inspection Date':date,'Followup Inspection Required':followup,'Viol Code':code,'Viol Critical Set':'Core Item','Viol Description':'Synthetic test violation','Viol Observations':observations}
    root=ET.Element('worksheet',xmlns=NS); data=ET.SubElement(root,'sheetData')
    def col(n):
        c=''
        while n:
            n,k=divmod(n-1,26); c=chr(65+k)+c
        return c
    for i, row in enumerate([dict(zip(fields,fields)),values,*[dict(values,**r) for r in extra_rows]],1):
        e=ET.SubElement(data,'row',r=str(i))
        for j,h in enumerate(fields,2): # sparse A column, like original XLSX
            if h not in row: continue
            c=ET.SubElement(e,'c',r=col(j)+str(i),t='inlineStr'); ET.SubElement(ET.SubElement(c,'is'),'t').text=row[h]
    out=io.BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{NS}"/>')
        z.writestr('xl/worksheets/sheet1.xml',ET.tostring(root))
    return out.getvalue()

class FakeKV:
    def __init__(self): self.values={}; self.meta={}; self.omit=set()
    def add(self,name,raw,at=THEN):
        digest=sha(raw); ident=sha((name+'\n'+digest).encode()); key='uploads/'+ident
        self.values[key]=raw; self.meta[key]={'schema_version':1,'id':ident,'name':name,'bytes':len(raw),'sha256':digest,'uploaded_at':at,'media_type':MEDIA}; return ident
    def list_uploads(self): return [{'name':k,'metadata':v} for k,v in self.meta.items() if k not in self.omit]
    def get_value(self,key,limit=None): return self.values[key]
    def get_json(self,key): return copy.deepcopy(self.values.get(key))
    def put_json(self,key,value): self.values[key]=copy.deepcopy(value)

class FakePages:
    def __init__(self): self.files=None; self.published=0; self.verified=0; self.fail=False
    def publish(self,folder):
        assert {x.name for x in folder.iterdir()}=={'index.html','inspections.json','_headers'}
        if self.fail: raise ServiceError('simulated_deployment_failure')
        self.files={x.name:x.read_bytes() for x in folder.iterdir()}; self.published+=1
        self.verify(folder)
    def verify(self,folder):
        if self.fail or self.files!={x.name:x.read_bytes() for x in folder.iterdir()}: raise ServiceError('simulated_verification_failure')
        self.verified+=1

class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.kv=FakeKV(); self.pages=FakePages(); self.raw=workbook(extra_rows=({},)); self.id=self.kv.add('baseline.xlsx',self.raw)
        base,audit,_=build([Report('baseline.xlsx',self.raw)])
        self.baseline={'schema_version':1,'files':[{k:v for k,v in self.kv.meta['uploads/'+self.id].items() if k in ('id','name','bytes','sha256')}], 'summary':audit['summary'],'record_digest':baseline_fingerprint(base['inspections']),'known_conflicts':[]}
    def sync(self): return synchronize(self.kv,self.pages,now=NOW,baseline=self.baseline)
    def test_initial_noop_and_duplicate(self):
        s=self.sync(); self.assertEqual(s['summary']['inspections'],1); self.assertEqual(s['summary']['violations'],1); self.assertEqual(self.pages.published,1)
        self.sync(); self.assertEqual(self.pages.published,1)
        dup=self.kv.add('renamed.xlsx',self.raw); s=self.sync(); self.assertEqual(s['summary']['inspections'],1); self.assertEqual(s['summary']['violations'],1); self.assertIn('Identical',self.kv.values[STATUS]['files'][dup]['message'])
        data=json.loads(self.pages.files['inspections.json']); self.assertNotIn('sourceDatabase',data['inspections'][0]); self.assertNotIn('sourceFiles',data['meta']); self.assertNotIn(b'Newsroom updater',self.pages.files['index.html'])
    def test_followup_and_same_day_different_type(self):
        self.sync(); self.kv.add('followup.xlsx',workbook(date='2026-02-03',itype='Follow-up')); self.kv.add('pool.xlsx',workbook(facility='Pool')); self.kv.add('complaint.xlsx',workbook(itype='Complaint'))
        s=self.sync(); self.assertEqual(s['summary']['inspections'],4); self.assertEqual(s['summary']['violations'],4)
    def test_missing_baseline(self):
        self.kv.omit.add('uploads/'+self.id)
        with self.assertRaisesRegex(ServiceError,'baseline_uploads_missing'): self.sync()
        self.assertIsNone(self.pages.files)
    def test_accepted_listing_gap(self):
        self.sync(); self.kv.omit.add('uploads/'+self.id); self.assertEqual(self.sync()['summary']['inspections'],1)
    def test_new_invalid_workbook_and_exclusion(self):
        self.sync(); old=copy.deepcopy(self.pages.files); bad=self.kv.add('bad.xlsx',b'bad file')
        self.kv.add('new.xlsx',workbook(date='2026-02-01'))
        with self.assertRaisesRegex(ReportRejected,'workbook_validation_failed'): self.sync()
        self.assertEqual(self.pages.files,old); self.assertEqual(self.kv.values[STATUS]['files'][bad]['state'],'rejected')
        self.kv.values[EXCLUDED]={'schema_version':1,'ids':[bad]}; self.assertEqual(self.sync()['summary']['inspections'],2); self.assertEqual(self.kv.values[STATUS]['files'][bad]['state'],'excluded'); self.assertIn('uploads/'+bad,self.kv.values)
    def test_revised_filename_and_conflict(self):
        self.sync(); old=copy.deepcopy(self.pages.files); changed=self.kv.add('baseline.xlsx',workbook(date='2026-02-01'))
        with self.assertRaisesRegex(ReportRejected,'changed_filename_editor_review_required'): self.sync()
        self.kv.values[EXCLUDED]={'schema_version':1,'ids':[changed]}; self.kv.add('conflict.xlsx',workbook(followup='Yes'))
        with self.assertRaisesRegex(ReportRejected,'overlapping_record_conflict_editor_review_required'): self.sync()
        self.assertEqual(self.pages.files,old)
    def test_failed_deployment_not_acknowledged(self):
        self.sync(); old=copy.deepcopy(self.kv.values[STATE]); n=self.kv.add('new.xlsx',workbook(date='2026-02-01')); self.pages.fail=True
        with self.assertRaisesRegex(ServiceError,'simulated_deployment_failure'): self.sync()
        self.assertEqual(self.kv.values[STATE],old); self.assertEqual(self.kv.values[STATUS]['files'][n]['state'],'stored')
        self.pages.fail=False; self.assertEqual(self.sync()['summary']['inspections'],2)
    def test_hash_mismatch(self):
        self.sync(); n=self.kv.add('new.xlsx',workbook(date='2026-02-01')); self.kv.values['uploads/'+n]=b'tampered'
        with self.assertRaisesRegex(ServiceError,'source_content_hash_mismatch'): self.sync()
    def test_cannot_exclude_baseline(self):
        self.kv.values[EXCLUDED]={'schema_version':1,'ids':[self.id]}
        with self.assertRaisesRegex(ServiceError,'cannot_exclude'): self.sync()
    def test_recent_upload_held(self):
        self.sync(); self.kv.add('new.xlsx',workbook(date='2026-02-01'),at=NOW)
        with self.assertRaisesRegex(ServiceError,'recent_upload_pending'): self.sync()
    def test_baseline_reconciliation(self):
        self.baseline['record_digest']='0'*64
        with self.assertRaisesRegex(ServiceError,'baseline_reconciliation_failed'): self.sync()
    def test_metadata_rejects_wrong_namespace_contract(self):
        item=self.kv.list_uploads()[0]; item=copy.deepcopy(item); item['metadata']['media_type']='text/csv'
        with self.assertRaisesRegex(ServiceError,'invalid_upload_contract'): metadata(item)

if __name__=='__main__': unittest.main()
