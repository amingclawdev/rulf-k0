""





import hashlib
import json
import re
from itertools import accumulate

# A number is its text in one normal form (w397, FORMAT "Numbers"). An integer is an int, whose text
# that is. A decimal read from a text is a Number and never a binary float; a float is one a method
# or a caller computed, and is written as its shortest digits in the same form.
LONGEST = 4096      # characters of a number, as written and in the normal form
_TOKEN = re.compile(r"(-?)(0|[1-9][0-9]*)(?:\.([0-9]+))?(?:[eE]([+-]?)([0-9]+))?", re.ASCII)
_NORMAL = re.compile(r"-?(?:0|[1-9][0-9]*)\.(?:0|[0-9]*[1-9])", re.ASCII)
_DIGIT = re.compile(r"[0-9]", re.ASCII)
_LONG = re.compile(r"[0-9]{%d}" % LONGEST, re.ASCII)


class NumberTooLong(ValueError):
    def __init__(self, length="more"):
        super().__init__(f"number too long: {length} characters, at most {LONGEST}")


class NotHeld(ValueError):
    """The number is not what the language would write back."""

    def __init__(self, text=""):
        super().__init__("number not held")


def normal(token):
    """The normal form of a JSON number token, by rules on its text alone."""
    if len(token) > LONGEST:
        raise NumberTooLong(len(token))
    if _NORMAL.fullmatch(token) and token != "-0.0":
        return token
    m = _TOKEN.fullmatch(token)
    if m is None:
        raise ValueError("not a JSON number")
    sign, whole, fraction, below, exponent = m.groups()
    if fraction is None and exponent is None:
        return "0" if whole == "0" else sign + whole
    digits = whole + (fraction or "")
    if not digits.strip("0"):
        return "0.0"
    exponent = (exponent or "").lstrip("0") or "0"
    if len(exponent) > 5:       # further than any token of LONGEST characters can bring back
        raise NumberTooLong()
    point = len(whole) + (-int(exponent) if below == "-" else int(exponent))
    kept = digits.lstrip("0")
    point -= len(digits) - len(kept)
    digits = kept.rstrip("0")
    n = len(digits)             # the value is 0.DIGITS times ten to the `point`
    size = len(sign) + (2 - point + n if point <= 0 else point + 2 if point >= n else n + 1)
    if size > LONGEST:
        raise NumberTooLong(size)
    if point <= 0:
        return f"{sign}0.{'0' * -point}{digits}"
    if point >= n:
        return f"{sign}{digits}{'0' * (point - n)}.0"
    return f"{sign}{digits[:point]}.{digits[point:]}"


def written(value):
    """The text of a 64-bit float: Python's repr has the shortest digits, of those the nearest, of two
    equally near the one with an even last digit."""
    text = repr(value)
    if "n" in text:             # inf, nan
        raise ValueError(f"Out of range float values are not JSON compliant: {text}")
    return normal(text) if "e" in text or text == "-0.0" else text


def held(token):
    """The float a method gets for a number written with a point or an exponent."""
    text = normal(token)
    value = float(text)
    if value - value != 0.0 or written(value) != text:
        raise NotHeld(text)
    return value


class Number:
    """A decimal as its normal text. It equals a float whose text is the same, and no integer."""

    __slots__ = ("text",)

    def __init__(self, token):
        object.__setattr__(self, "text", normal(token))

    def __setattr__(self, name, value):
        raise AttributeError("a number does not change")

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def __reduce__(self):
        return Number, (self.text,)

    def __eq__(self, other):
        if type(other) is Number:
            return self.text == other.text
        if type(other) is float:
            return other - other == 0.0 and self.text == written(other)
        return NotImplemented

    def __hash__(self):
        return hash(float(self.text))

    def __bool__(self):
        return self.text != "0.0"

    def __float__(self):
        return held(self.text)

    def __repr__(self):
        return self.text


# A Number passes the encoder as a text that no JSON value of the kernel can hold (a lone surrogate);
# the quotes and the mark are taken off after it.
_MARK = "\ud800"
_MARKED = re.compile(r'"(?:\ud800|\\ud800)([-0-9.]+)"')


def _encode(value, **form):
    marks = 0

    def mark(item):
        nonlocal marks
        if type(item) is not Number:
            raise TypeError(f"Object of type {type(item).__name__} is not JSON serializable")
        marks += 1
        return _MARK + item.text

    text = json.JSONEncoder(ensure_ascii=form.pop("ensure_ascii", False), allow_nan=False, default=mark, **form).encode(value)
    if marks:
        plain, n = _MARKED.subn(r"\1", text)
        if n == marks:          # else a text of the value has the mark itself, and has no UTF-8 form
            text = plain
    return text


def _numbered(value):
    """The value with a Number for each float whose repr is not its text."""
    if type(value) is float:
        text = written(value)
        return value if text == repr(value) else Number(text)
    if isinstance(value, dict):
        return {k: _numbered(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_numbered(v) for v in value]
    return value


_ODD = re.compile(r"[0-9]e[-+][0-9]|-0\.0(?![0-9])")


def text(value, **form):
    """JSON text for readers, in the form asked for, its numbers in their normal form. It takes what
    `json` takes; what is stored or compared goes through canonical_bytes()."""
    found = _encode(value, **form)
    return _encode(_numbered(value), **form) if _ODD.search(found) else found










MAX_DEPTH = 64
INTERNAL_DEPTH = 128


class TooDeep(ValueError):
    ""


def _check_types(value, max_depth):
    """Whether a float is in it whose repr is not its text."""

    stack, odd = [(value, 0)], False
    while stack:
        item, level = stack.pop()
        if type(item) is dict:
            if level + 1 > max_depth:
                raise TooDeep(f"JSON value nested deeper than {max_depth} levels")
            for key, sub in item.items():
                if type(key) is not str:
                    raise ValueError("JSON object keys must be strings")
                stack.append((sub, level + 1))
        elif type(item) is list:
            if level + 1 > max_depth:
                raise TooDeep(f"JSON value nested deeper than {max_depth} levels")
            stack.extend((sub, level + 1) for sub in item)
        elif type(item) is float:
            odd = odd or written(item) != repr(item)
        elif type(item) is int:
            if item.bit_length() > 13000:       # LONGEST digits have 13,604 bits
                _short(item)
        elif item is not None and type(item) not in (str, bool, Number):
            raise ValueError("Value is outside JSON types")
    return odd


_KEYS, _LEAVES = {str}, {str, bool, type(None)}
_KNOWN = _LEAVES | {int, float, Number, dict, list}


def _kinds(value, max_depth):
    """The types of the items in it, or None when _check_types() has to look at each: it is no list or
    record, too deep, or has a type of its own. One look at the types of a container, not one an item."""
    found = set()
    if type(value) not in (dict, list):
        return None
    stack = [(value, 1)]
    while stack:
        item, level = stack.pop()
        if level > max_depth:
            return None
        if len(item) < 12:          # a set costs more than the look at so few
            level += 1
            if type(item) is dict:
                for key in item:
                    if type(key) is not str:
                        return None
                item = item.values()
            for sub in item:
                kind = type(sub)
                if kind is dict or kind is list:
                    stack.append((sub, level))
                elif kind is not str:
                    found.add(kind)
            continue
        if type(item) is dict:
            if item and set(map(type, item)) != _KEYS:
                return None
            item = item.values()
        kinds = set(map(type, item))
        if kinds <= _LEAVES:
            continue
        found |= kinds
        if dict in kinds or list in kinds:
            level += 1
            stack.extend([(sub, level) for sub in item if type(sub) is dict or type(sub) is list])
    return found if found <= _KNOWN else None


def _short(item):
    try:
        size = len(str(item))
    except ValueError:                          # past what Python writes at all
        raise NumberTooLong() from None
    if size > LONGEST:
        raise NumberTooLong(size)


def check_depth(value, max_depth=MAX_DEPTH):
    ""
    kinds = _kinds(value, max_depth)
    if kinds is None or int in kinds or float in kinds:
        _check_types(value, max_depth)
    return value


_PLAIN = json.JSONEncoder(ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"),
                          check_circular=False)       # behind _kinds(), which ends at a cycle


def canonical_bytes(value, max_depth=INTERNAL_DEPTH):
    """Serialize without implicit coercions."""
    kinds = _kinds(value, max_depth)
    if kinds is not None:
        try:
            found = _encode(value, sort_keys=True, separators=(",", ":")) if Number in kinds \
                else _PLAIN.encode(value)
        except (ValueError, RecursionError):    # which number it is, below
            found = None
        # A run of LONGEST digits has one of these places; whether it is a number is seen below too.
        if found is not None and not (int in kinds and _DIGIT.search(found[::LONGEST])) \
                and not (float in kinds and _ODD.search(found)):
            return found.encode("utf-8")
    if _check_types(value, max_depth):
        value = _numbered(value)
    try:
        return _encode(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except RecursionError as exc:       # not reachable under the bound
        raise TooDeep("JSON value is cyclic or too deep") from exc


def digest(value):
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class DuplicateKey(ValueError):
    pass


def _unique(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        seen = set()
        for k, _ in pairs:
            if k in seen:
                raise DuplicateKey(f"duplicate key {k!r}")
            seen.add(k)
    return out


_STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.S)
_NOT_BRACKET = re.compile(r"[^\[\]{}]+")
_STEP = {"[": 1, "{": 1, "]": -1, "}": -1}


def text_depth(text):
    ""


    brackets = _NOT_BRACKET.sub("", _STRING.sub("", text))
    if not brackets:
        return 0
    levels = list(accumulate(map(_STEP.__getitem__, brackets)))
    if min(levels) < 0:
        raise ValueError("JSON text closes a bracket it did not open")
    return max(levels)


_SURROGATE = re.compile(r"\\u[dD][89a-fA-F]")


def _integer(token):
    if len(token) > LONGEST:
        raise NumberTooLong(len(token))
    return int(token)


def loads(text, max_depth=INTERNAL_DEPTH, *, decimal=Number):
    """`decimal`: what a number with a point or an exponent becomes, given its token: held() for a method."""



    utf8 = isinstance(text, (bytes, bytearray))
    if utf8:
        text = bytes(text).decode("utf-8")
    if not isinstance(text, str):
        raise ValueError("Expected JSON bytes or text")

    def bounded():
        if text_depth(text) > max_depth:
            raise TooDeep(f"JSON text nested deeper than {max_depth} levels")

    def bad_constant(name):
        raise ValueError(f"non-finite number {name}")
    try:
        value = json.loads(text, object_pairs_hook=_unique, parse_constant=bad_constant, parse_float=decimal,
                           parse_int=_integer if _LONG.search(text) else None)
    except RecursionError as exc:       # not reachable under the bound
        bounded()
        raise TooDeep("JSON value is too deep") from exc
    except ValueError:
        bounded()                       # the depth, and a bracket closed too often, are said first
        raise
    if text.count("[") + text.count("{") > max_depth and _kinds(value, max_depth) is None:
        bounded()
    if _SURROGATE.search(text) or not (utf8 or text.isascii()):
        canonical_bytes(value, max_depth)       # unpaired surrogates
    return value
