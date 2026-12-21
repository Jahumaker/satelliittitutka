import copy
import unittest
from datetime import datetime, timezone, timedelta
from check_health import assess


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
        self.manifest = {'schema_version': 1, 'build_run_id': '123',
                         'data_downloaded_at': self.now.isoformat(),
                         'source_checked_at': self.now.isoformat(),
                         'source_status': 'updated', 'satellite_count': 16000,
                         'targets': {str(n): {'name': str(n), 'epoch': self.now.isoformat()}
                                     for n in (59103, 68762)}}

    def check(self, **kwargs):
        return assess(self.manifest, now=self.now, **kwargs)

    def test_healthy(self):
        self.assertEqual(self.check(expected_run='123')['status'], 'ok')

    def test_old_data_warning_and_error(self):
        for hours, status in [(9, 'warning'), (25, 'error')]:
            self.manifest['data_downloaded_at'] = (self.now - timedelta(hours=hours)).isoformat()
            self.assertEqual(self.check()['status'], status)

    def test_missing_target(self):
        del self.manifest['targets']['59103']
        self.assertEqual(self.check()['issues'][0]['code'], 'target_missing')

    def test_old_target(self):
        self.manifest['targets']['59103']['epoch'] = (self.now - timedelta(hours=49)).isoformat()
        self.assertEqual(self.check()['status'], 'error')

    def test_bad_timestamps(self):
        for value in [None, 'bad', (self.now + timedelta(hours=1)).isoformat()]:
            self.manifest['source_checked_at'] = value
            self.assertEqual(self.check()['status'], 'error')

    def test_utc_epoch_without_zone(self):
        self.manifest['targets']['59103']['epoch'] = '2026-12-21T12:00:00.000000'
        self.assertEqual(self.check()['status'], 'ok')

    def test_publication_mismatch(self):
        self.assertEqual(self.check(expected_run='456')['status'], 'error')

    def test_latest_run_failure(self):
        self.assertEqual(self.check(latest={'id': 123, 'status': 'completed', 'conclusion': 'failure'})['status'], 'error')

    def test_publication_behind(self):
        self.assertEqual(self.check(latest={'id': 456, 'status': 'completed', 'conclusion': 'success'})['status'], 'error')

    def test_source_error(self):
        self.manifest['source_status'] = 'transient_error'
        self.assertEqual(self.check()['status'], 'error')

    def test_empty_count(self):
        self.manifest['satellite_count'] = 0
        self.assertEqual(self.check()['status'], 'error')

    def test_source_unchanged(self):
        self.manifest['source_status'] = 'unchanged'
        self.assertEqual(self.check()['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
