"""Incremental reader for the installed CG1 controller format."""
from cuegrid.score import api as score
from cuegrid.wire import api as wire


MAGIC = b'CG1\n'
BY_CODE = {ord(code): code for code in score.CODES}


class LineReader:
    def __init__(self):
        self.position = 0
        self.items = []
        self.pending = None
        self.done = False

    def feed(self, chunk):
        if self.position + len(chunk) > wire.TAPE_LIMIT:
            raise wire.Invalid('tape exceeds the upload limit')
        for byte in chunk:
            self.consume(byte)
            self.position += 1

    def consume(self, byte):
        index = self.position
        if index < len(MAGIC):
            if byte != MAGIC[index]:
                raise wire.Invalid(f'unknown tape marker at byte {index}')
            return
        if self.done:
            raise wire.Invalid(f'bytes follow the end marker at byte {index}')
        if self.pending is None:
            if byte in BY_CODE or byte == ord('.'):
                self.pending = byte
                return
            raise wire.Invalid(f'invalid cue byte at {index}')
        if byte != 10:
            raise wire.Invalid(f'cue at byte {index - 1} requires a newline')
        if self.pending == ord('.'):
            self.done = True
        else:
            if len(self.items) >= score.MAX_TICKS:
                raise wire.Invalid('tape has too many cues')
            start = (index - 1) * 8
            self.items.append(score.Cue(BY_CODE[self.pending], wire.BitSpan(start, start + 8)))
        self.pending = None

    def finish(self):
        if not self.done:
            raise wire.Invalid('tape ended before the end marker')
        if not self.items:
            raise wire.Invalid('tape has no cues')
        return tuple(self.items)

    @property
    def waiting_for(self):
        if self.done:
            return 'sealed'
        if self.position < len(MAGIC):
            return 'header'
        return 'linefeed' if self.pending is not None else 'cue'


def audit_read(raw, tape):
    """Check that CG1 receipts still point to the exact original symbol bytes."""
    if tape.format != 'CG1':
        raise wire.Invalid('line recording audit requires CG1')
    line_header(raw)
    if len(raw) != len(MAGIC) + len(tape.cues) * 2 + 2:
        raise wire.Invalid('line recording length disagrees with its cue index')
    for i, event in enumerate(tape.cues):
        offset = len(MAGIC) + i * 2
        if event.evidence != wire.BitSpan(offset * 8, (offset + 1) * 8):
            raise wire.Invalid(f'line recording receipt has the wrong position at tick {i}')
        if raw[offset:offset + 2] != event.code.encode('ascii') + b'\n':
            raise wire.Invalid(f'line recording receipt has the wrong symbol at tick {i}')
    return len(tape.cues)


def line_header(raw):
    if raw[:len(MAGIC)] != MAGIC:
        raise wire.Invalid('line recording magic does not match its stored format')
    if raw[-2:] != b'.\n':
        raise wire.Invalid('line recording end marker is missing')
