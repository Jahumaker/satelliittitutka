"""Offline regression tests. No provider requests are made."""
import importlib.util, tempfile, unittest, json, os, urllib.error
from pathlib import Path
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
spec = importlib.util.spec_from_file_location('updater', Path(__file__).with_name('update_orbits.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class UpdaterTests(unittest.TestCase):
 def setUp(self):
  self.temp = tempfile.TemporaryDirectory()
  self.data = Path(self.temp.name)
  self.patches = [patch.object(m, key, self.data / name) for key, name in [('PAUSE','blocked.json'),('CHECK','check.json'),('STATUS','status.json'),('TARGET','orbits.json')]]
  self.patches += [patch.object(m,'DATA',self.data), patch.dict(os.environ,{'RESUME_SOURCE':'false'})]
  for p in self.patches:p.start()
  self.old={'generatedAt':(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(),'groups':['active'],'sourceUpdatedAt':'2026-01-01T00:00:00+00:00','satellites':[]}
  m.write_json(m.TARGET,self.old)
 def tearDown(self):
  for p in reversed(self.patches):p.stop()
  self.temp.cleanup()
 def test_classification(self):
  for code in [408,500,502,503,504]: self.assertTrue(m.transient_error(urllib.error.HTTPError('u',code,'x',{},None)))
  for code in [301,400,401,403,404,429]: self.assertFalse(m.transient_error(urllib.error.HTTPError('u',code,'x',{},None)))
  self.assertTrue(m.transient_error(TimeoutError()))
  self.assertTrue(m.transient_error(urllib.error.URLError('DNS')))
  self.assertFalse(m.transient_error(ValueError('invalid catalogue')))
 def test_timeout_preserves_data_and_cools_down(self):
  with patch.object(m,'fetch_text',side_effect=TimeoutError('timed out')) as fetch:
   self.assertEqual(m.main(),1);self.assertEqual(fetch.call_count,1)
   self.assertEqual(json.loads(m.TARGET.read_text()),self.old)
   self.assertEqual(json.loads(m.STATUS.read_text())['status'],'transient_error')
   self.assertNotIn('checkedAt',json.loads(m.STATUS.read_text()))
   with patch.dict(os.environ,{'RESUME_SOURCE':'true'}):self.assertEqual(m.main(),1)
   self.assertEqual(fetch.call_count,1)
 def test_expired_transient_recovers_without_resume(self):
  m.write_json(m.PAUSE,{'kind':'transient','retryNotBefore':'2020-01-01T00:00:00+00:00'})
  listing=json.dumps([{'FILE_NAME':'gp-data.csv','FILE_MTIME':'2026-01-01 00:00:00 UTC'}])
  with patch.object(m,'fetch_text',return_value=listing) as fetch:
   self.assertEqual(m.main(),0);self.assertEqual(fetch.call_count,1)
  self.assertFalse(m.PAUSE.exists());self.assertEqual(json.loads(m.STATUS.read_text())['status'],'unchanged')
  self.assertEqual(json.loads(m.TARGET.read_text()),self.old)
 def test_provider_blocks_stay_blocked(self):
  for code in [403,429]:
   m.CHECK.unlink(missing_ok=True);m.PAUSE.unlink(missing_ok=True)
   with patch.object(m,'fetch_text',side_effect=urllib.error.HTTPError('u',code,'blocked',{},None)) as fetch:
    self.assertEqual(m.main(),1);self.assertEqual(m.main(),1);self.assertEqual(fetch.call_count,1)
    self.assertEqual(json.loads(m.PAUSE.read_text())['kind'],'blocked')
 def test_hourly_directory_guard(self):
  m.write_json(m.CHECK,{'attemptedAt':m.now()})
  with patch.object(m,'fetch_text') as fetch:self.assertEqual(m.main(),0);fetch.assert_not_called()
 def test_download_success_records_both_times(self):
  listing=json.dumps([{'FILE_NAME':'gp-data.csv','FILE_MTIME':'2026-12-06 00:00:00 UTC'}])
  row={'OBJECT_NAME':'TEST','NORAD_CAT_ID':1,'EPOCH':'2026-12-06T00:00:00','MEAN_MOTION':15,'ECCENTRICITY':0.01,'INCLINATION':90,'RA_OF_ASC_NODE':0,'ARG_OF_PERICENTER':0,'MEAN_ANOMALY':0,'BSTAR':0}
  import csv,io
  buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=row.keys());writer.writeheader();writer.writerow(row)
  with patch.object(m,'fetch_text',side_effect=[listing,buf.getvalue()]) as fetch:
   self.assertEqual(m.main(),0);self.assertEqual(fetch.call_count,2)
  state=json.loads(m.STATUS.read_text());self.assertEqual(state['status'],'updated');self.assertTrue(state['checkedAt']);self.assertTrue(state['downloadedAt'])
 def test_legacy_pause_needs_manual_review(self):
  m.write_json(m.PAUSE,{'error':'old timeout'})
  with patch.object(m,'fetch_text') as fetch:self.assertEqual(m.main(),1);fetch.assert_not_called()

if __name__=='__main__':unittest.main()
