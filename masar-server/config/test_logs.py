"""The log files are bounded, separate per process, and created only when something is written."""
import logging
import logging.handlers
import tempfile
from pathlib import Path
from unittest import TestCase

from config.logs import BACKUPS, MAX_BYTES, logging_config


class LogConfigTests(TestCase):
    def test_each_process_writes_its_own_bounded_file(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            server, worker = logging_config('server', folder), logging_config('worker', folder)
            self.assertNotEqual(server['handlers']['file']['filename'], worker['handlers']['file']['filename'])
            options = {key: value for key, value in server['handlers']['file'].items() if key not in ('class', 'formatter')}
            handler = logging.handlers.RotatingFileHandler(**options)
            try:
                self.assertEqual(list(folder.iterdir()), [])
                record = logging.LogRecord('masar', logging.WARNING, __file__, 1, 'x' * 1000, None, None)
                for _ in range(MAX_BYTES // 1000 * (BACKUPS + 2)):
                    handler.emit(record)
            finally:
                handler.close()
            self.assertEqual(sorted(path.name for path in folder.iterdir()),
                             ['server.log'] + [f'server.log.{number}' for number in range(1, BACKUPS + 1)])
            self.assertLessEqual(max(path.stat().st_size for path in folder.iterdir()), MAX_BYTES)

    def test_request_lines_stay_out_and_job_lines_stay_in(self):
        loggers = logging_config('server', Path('.'))['loggers']
        self.assertEqual((loggers['django.server']['level'], loggers['django']['level'], loggers['masar']['level']),
                         ('WARNING', 'WARNING', 'INFO'))
        for logger in loggers.values():
            self.assertEqual((logger['handlers'], logger['propagate']), (['console', 'file'], False))
