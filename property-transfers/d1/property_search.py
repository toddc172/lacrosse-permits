"""Resumable property-only index backfill, using the importer's existing usage budget."""
import hashlib
import json
import sqlite3
from pathlib import Path
from cloudflare_client import ServiceError

POLICY = 'property-only-v1'
BATCH_SIZE = 200

def property_expression(alias='t'):
    return (f"coalesce(json_extract({alias}.record_json,'$.property_address_reported'),'') || ' ' || "
            f"{alias}.parcel_number || ' ' || {alias}.municipality || ' ' || {alias}.county")

def ensure_property_search(db):
    policy=db.query("SELECT value FROM settings WHERE name='property_search_policy'")
    if policy and policy[0]['value']==POLICY:return
    if policy and policy[0]['value']!='building':raise ServiceError('unrecognized_property_search_policy')
    # Submit each complete SQL statement separately, including entire triggers.
    # This avoids depending on multi-statement REST response behavior.
    statement=''
    for line in Path(__file__).with_suffix('.sql').read_text().splitlines(keepends=True):
        statement+=line
        if sqlite3.complete_statement(statement):
            db.query(statement);statement=''
    if statement.strip():raise ServiceError('invalid_property_search_schema')
    cursor_row=db.query("SELECT value FROM settings WHERE name='property_search_cursor'")
    try:
        cursor=int(cursor_row[0]['value'])
        if cursor<0:raise ValueError()
    except (ValueError,TypeError,IndexError,KeyError):raise ServiceError('invalid_property_search_cursor') from None
    while True:
        rows=db.query('SELECT rowid FROM transfers WHERE rowid>? ORDER BY rowid LIMIT ?',[cursor,BATCH_SIZE])
        if not rows:break
        end=rows[-1]['rowid']
        # A completed insert whose response is lost is safe to repeat. The side
        # table's primary key prevents duplicate FTS inserts. Save the cursor only
        # AFTER the insert returns successfully; do not rely on cross-request atomicity.
        db.query('INSERT OR IGNORE INTO transfer_property_content(rowid,search_text) '
                 'SELECT t.rowid,'+property_expression()+' FROM transfers t WHERE t.rowid>? AND t.rowid<=?',[cursor,end])
        db.query("UPDATE settings SET value=? WHERE name='property_search_cursor'",[str(end)])
        cursor=end
        print(f'Property-only search indexing: processed through internal row {cursor}.')
    missing=db.query('SELECT t.rowid FROM transfers t LEFT JOIN transfer_property_content p ON p.rowid=t.rowid '
                     'WHERE p.rowid IS NULL OR p.search_text<>('+property_expression()+') LIMIT 1')
    if missing:raise ServiceError('property_search_reconciliation_failed')
    db.query("INSERT INTO transfer_property_search(transfer_property_search,rank) VALUES('integrity-check',1)")
    # Invalidate old pagination revisions without changing transfer data or dates.
    current=json.loads(db.query("SELECT value FROM settings WHERE name='public'")[0]['value'])
    revision=hashlib.sha256((current['revision']+'\n'+POLICY).encode()).hexdigest()
    db.query("UPDATE settings SET value=json_set(value,'$.revision',?) WHERE name='public'",[revision])
    db.query("UPDATE settings SET value=? WHERE name='property_search_policy'",[POLICY])
    print('Property-only search index ready. Party names remain stored and displayed.')
