"""Final exports run at once, one at a time; audio and previews go before source clipping."""
from contextlib import ExitStack, contextmanager
import fcntl
from pathlib import Path
import time


@contextmanager
def processing_slot(path, *, priority='audio', check=lambda: None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if priority == 'export':
        # A clipping job holds the shared slot for a whole video (often tens of minutes), so a final
        # export would sit behind it. Exports skip the shared slot and only wait for each other.
        with path.with_name('.export-slot.lock').open('a') as own:
            while True:
                check()
                try:
                    fcntl.flock(own, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(.1)
            yield
        return
    order = ('export', 'audio', 'clipping')
    rank = order.index(priority)
    with ExitStack() as files:
        gates = [files.enter_context(path.with_name(f'.{level}-priority.lock').open('a'))
                 for level in order[:min(rank + 1, 2)]]
        slot = files.enter_context(path.open('a'))
        own_gate = gates.pop() if rank < 2 else None
        if own_gate:
            while True:
                check()
                try:
                    fcntl.flock(own_gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(.1)
        while True:
            check()
            acquired = []
            try:
                for gate in gates:
                    fcntl.flock(gate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired.append(gate)
                fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                break
            finally:
                for gate in reversed(acquired):
                    fcntl.flock(gate, fcntl.LOCK_UN)
            time.sleep(.1)
        if own_gate:
            fcntl.flock(own_gate, fcntl.LOCK_UN)
        yield
