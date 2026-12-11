"""Names and validated field shapes shared by shop commands."""
import re


NAME_PATTERN = re.compile(r'[a-z][a-z0-9_-]{0,47}\Z')


class Invalid(ValueError):
    """A station input is malformed."""


class Conflict(ValueError):
    """A requested change conflicts with local equipment state."""


class Missing(LookupError):
    """A requested part of the programme is absent."""


def name(value, label):
    if not isinstance(value, str) or not NAME_PATTERN.fullmatch(value):
        raise Invalid(f'{label} must be a lowercase shop identifier')
    return value


def bound(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise Invalid(f'{label} must be an integer from {low} to {high}')
    return value


def require(value, fields, origin):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise Invalid(f'{origin} requires fields {", ".join(fields)}')
    return value


def choice(value, candidates, label):
    if not isinstance(value, str) or value not in candidates:
        raise Invalid(f'{label} must be one of {", ".join(candidates)}')
    return value


def array(value, minimum, maximum, label):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise Invalid(f'{label} must contain {minimum} to {maximum} entries')
    return value


def boolean(value, label):
    if type(value) is not bool:
        raise Invalid(f'{label} must be true or false')
    return value


def ordered(values, label):
    if any(right <= left for left, right in zip(values, values[1:])):
        raise Invalid(f'{label} must be strictly increasing')
    return values


def empty(value, label):
    return require(value, (), label)


def one_of(value, shapes, label):
    if isinstance(value, dict):
        for fields in shapes:
            if set(value) == set(fields):
                return value
    raise Invalid(f'{label} uses an unknown document shape')
