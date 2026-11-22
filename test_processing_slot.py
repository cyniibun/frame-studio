import fcntl
import tempfile
import threading
import unittest
from pathlib import Path

from processing_slot import processing_slot


class ProcessingSlotTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.slot = Path(temp.name) / '.clipping-worker.lock'

    def enters(self, priority, timeout=1):
        entered = threading.Event()
        stop = threading.Event()
        def run():
            def check():
                if stop.is_set():
                    raise InterruptedError
            try:
                with processing_slot(self.slot, priority=priority, check=check):
                    entered.set()
            except InterruptedError:
                pass
        thread = threading.Thread(target=run)
        thread.start()
        result = entered.wait(timeout)
        stop.set()
        thread.join(2)
        return result

    def test_export_starts_while_clipping_holds_the_slot(self):
        with processing_slot(self.slot, priority='clipping'):
            self.assertTrue(self.enters('export'))
            self.assertFalse(self.enters('audio', timeout=.4))

    def test_exports_still_wait_for_each_other(self):
        with processing_slot(self.slot, priority='export'):
            self.assertFalse(self.enters('export', timeout=.4))
        self.assertTrue(self.enters('export'))


if __name__ == '__main__':
    unittest.main()
