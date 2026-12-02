-- Separate property-only text from retained party names. Existing data is not changed.
CREATE TABLE IF NOT EXISTS transfer_property_content (
 rowid INTEGER PRIMARY KEY, search_text TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS transfer_property_search USING fts5(
 search_text,content='transfer_property_content',content_rowid='rowid'
);
CREATE TRIGGER IF NOT EXISTS property_content_insert AFTER INSERT ON transfer_property_content BEGIN
 INSERT INTO transfer_property_search(rowid,search_text) VALUES(new.rowid,new.search_text);
END;
CREATE TRIGGER IF NOT EXISTS property_content_delete AFTER DELETE ON transfer_property_content BEGIN
 INSERT INTO transfer_property_search(transfer_property_search,rowid,search_text) VALUES('delete',old.rowid,old.search_text);
END;
CREATE TRIGGER IF NOT EXISTS property_content_update AFTER UPDATE OF search_text ON transfer_property_content BEGIN
 INSERT INTO transfer_property_search(transfer_property_search,rowid,search_text) VALUES('delete',old.rowid,old.search_text);
 INSERT INTO transfer_property_search(rowid,search_text) VALUES(new.rowid,new.search_text);
END;
CREATE TRIGGER IF NOT EXISTS property_transfer_insert AFTER INSERT ON transfers BEGIN
 INSERT INTO transfer_property_content(rowid,search_text) VALUES(new.rowid,
  coalesce(json_extract(new.record_json,'$.property_address_reported'),'') || ' ' ||
  new.parcel_number || ' ' || new.municipality || ' ' || new.county);
END;
CREATE TRIGGER IF NOT EXISTS property_transfer_delete AFTER DELETE ON transfers BEGIN
 DELETE FROM transfer_property_content WHERE rowid=old.rowid;
END;
CREATE TRIGGER IF NOT EXISTS property_transfer_update AFTER UPDATE OF record_json,parcel_number,municipality,county ON transfers BEGIN
 INSERT INTO transfer_property_content(rowid,search_text) VALUES(new.rowid,
  coalesce(json_extract(new.record_json,'$.property_address_reported'),'') || ' ' ||
  new.parcel_number || ' ' || new.municipality || ' ' || new.county)
 ON CONFLICT(rowid) DO UPDATE SET search_text=excluded.search_text;
END;
INSERT OR IGNORE INTO settings(name,value) VALUES('property_search_policy','building');
INSERT OR IGNORE INTO settings(name,value) VALUES('property_search_cursor','0');
