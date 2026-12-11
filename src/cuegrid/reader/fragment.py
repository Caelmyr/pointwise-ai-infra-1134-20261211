"""Normalize local and HTTP byte fragments before interpreting a tape."""
from dataclasses import dataclass

from cuegrid.wire import api as wire


MAX_CHUNKS = 2 * wire.TAPE_LIMIT


@dataclass(frozen=True)
class Fragments:
    chunks: tuple

    @classmethod
    def from_documents(cls, document):
        values = wire.array(document, 1, MAX_CHUNKS, 'tape chunks')
        chunks = []
        length = 0
        for item in values:
            chunk = wire.from_base64(item, wire.TAPE_LIMIT - length, 'tape chunk')
            length += len(chunk)
            chunks.append(chunk)
        return cls(tuple(chunks))

    @classmethod
    def from_recording(cls, raw, widths):
        return cls(tuple(wire.capped_chunks(raw, widths, wire.TAPE_LIMIT, MAX_CHUNKS)))

    def byte_offsets(self):
        cursor = 0
        for chunk in self.chunks:
            stop = cursor + len(chunk)
            yield (cursor, stop)
            cursor = stop

    def raw(self):
        return b''.join(self.chunks)

    def documents(self):
        return [wire.to_base64(chunk) for chunk in self.chunks]

    def profile(self):
        sizes = [len(chunk) for chunk in self.chunks]
        total = sum(sizes)
        return {
            'fragment_count': len(sizes),
            'empty_fragments': sizes.count(0),
            'total_bytes': total,
            'first_split': next((end for _, end in self.byte_offsets() if 0 < end < total), None),
            'largest_fragment': max(sizes, default=0),
        }

    def prefix(self, size):
        wire.bound(size, 1, wire.TAPE_LIMIT, 'prefix size')
        seen = bytearray()
        for part in self.chunks:
            seen.extend(part[:size - len(seen)])
            if len(seen) == size:
                break
        return bytes(seen)
