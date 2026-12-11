"""Immutable document identities and bounded transport encoding."""
from base64 import b64decode, b64encode
from binascii import Error
from hashlib import sha256
import json
from pathlib import Path

from .fields import Invalid


DOC_LIMIT = 8 * 1024 * 1024
TAPE_LIMIT = 48 * 1024


def unique_keys(fields):
    output = {}
    for key, item in fields:
        if key in output:
            raise Invalid(f'JSON field {key} occurs twice')
        output[key] = item
    return output


def unsupported(value):
    raise Invalid(f'{value} is outside the JSON number domain')


def json_document(raw):
    if not raw or len(raw) > DOC_LIMIT:
        raise Invalid('invalid JSON document size')
    try:
        return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=unsupported)
    except Invalid:
        raise
    except (ValueError, RecursionError) as exc:
        raise Invalid('invalid JSON document') from exc


def read_file(path, limit):
    with Path(path).open('rb') as handle:
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise Invalid('file exceeds the supported document size')
    return raw


def document_at(path):
    return json_document(read_file(path, DOC_LIMIT))


def canonical(doc):
    return json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def identity(doc):
    return digest(canonical(doc).encode('ascii'))


def digest(raw):
    return sha256(raw).hexdigest()


def to_base64(raw):
    return b64encode(raw).decode('ascii')


def from_base64(text, limit, label):
    if not isinstance(text, str) or len(text) > (limit + 2) // 3 * 4:
        raise Invalid(f'{label} has an invalid encoded size')
    try:
        value = b64decode(text, validate=True)
    except (Error, ValueError) as exc:
        raise Invalid(f'{label} is not base64') from exc
    if len(value) > limit:
        raise Invalid(f'{label} exceeds the byte budget')
    return value


def fingerprint(value, label):
    if not isinstance(value, str) or len(value) != 64 or set(value) - set('0123456789abcdef'):
        raise Invalid(f'{label} must be a lowercase SHA-256 digest')
    return value


def sealed_bytes(document, data_key, digest_key, limit):
    expected = fingerprint(document[digest_key], digest_key)
    raw = from_base64(document[data_key], limit, data_key)
    if digest(raw) != expected:
        raise Invalid(f'{data_key} disagrees with its stored digest')
    return raw


def capped_chunks(raw, widths, limit, max_chunks):
    if len(raw) > limit:
        raise Invalid('recording exceeds byte limit')
    offset = 0
    for count, width in enumerate(widths, 1):
        if count >= max_chunks or type(width) is not int or not 0 <= width <= limit:
            raise Invalid('fragment layout exceeds controller limits')
        stop = min(offset + width, len(raw))
        yield raw[offset:stop]
        offset = stop
    yield raw[offset:]
