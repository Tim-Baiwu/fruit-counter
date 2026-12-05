import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import round2_queue as queue


class StatusTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(directory)
        self.page = self.folder / 'status.html'
        self.enterContext(patch.object(queue, 'out', self.folder))
        self.enterContext(patch.object(queue.time, 'sleep'))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_retry_transient_lock(self):
        update = queue._status
        attempts = []
        def flaky(stage):
            attempts.append(stage)
            if len(attempts) == 1:
                raise PermissionError('lock')
            update(stage)
        with patch.object(queue, '_status', flaky):
            self.assertTrue(queue.status('recover'))
        self.assertEqual(len(attempts), 2)
        self.assertIn('recover',self.page.read_text('utf-8'))

    @unittest.skipUnless(os.name == 'nt', 'Windows sharing rules')
    def test_locked_page_survives_and_recovers(self):
        self.page.write_text('old')
        with self.page.open('rb'):
            self.assertFalse(queue.status('busy'))
            self.assertEqual(self.page.read_text(),'old')
        self.assertTrue(queue.status('completed',terminal=True))
        self.assertIn('completed',self.page.read_text('utf-8'))

    def test_worker_failure_still_propagates(self):
        with patch.object(queue.subprocess, 'CREATE_NO_WINDOW', 0, create=True), patch.object(queue.subprocess,'Popen') as spawn:
            spawn.return_value.poll.return_value=1
            spawn.return_value.returncode=1
            with self.assertRaises(RuntimeError):
                queue.run('stage','worker.py')

    def test_finish_skips_training(self):
        with patch.object(queue.sys,'argv',['queue','--finish']),patch.object(queue,'run') as run:
            queue.main()
            self.assertEqual([call.args[1:] for call in run.call_args_list],
                             [('round2_eval.py','final'),('round2_eval.py','eval'),('round2_package.py',)])

