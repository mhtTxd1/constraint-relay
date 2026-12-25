"""Plaintext credential assignments in otherwise unstructured user text."""
import re


# Fold full-width ASCII only for matching. This mapping is one-to-one, so
# offsets still refer to the original text, including its punctuation.
_WIDE = re.compile(r"[Ａ-Ｚａ-ｚ＿－＂＇｀]")
_NARROW = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}

# Match the field and separator independently of the value. In particular,
# whitespace must never backtrack into a value or around a redaction marker.
# Allow environment prefixes (DB_PASSWORD) and adjacent Chinese prose, but
# never treat an unqualified "key" or a suffix like "monkey" as a credential.
_ASSIGNMENT = re.compile(
    r"""(?ix)
    (?:
        (?<![a-z0-9])(?:
            (?:api|access|private|secret|auth)[_ -]?key(?:[_ -]?id)?
            | (?:access|refresh|auth|api|session|id|bearer)[_ -]?token
            | (?:client|api)[_ -]?secret
            | password|passwd|pwd|passphrase|passcode|token|secret
            | (?P<cookie>cookie)|(?P<auth>authorization)
        )
        | 密[码碼]|口令|[密秘私][钥鑰]|金鑰|令牌|權杖|验证码|驗證碼
    )
    ["'\x60”’」]?\s*
    (?:
        (?:(?P<link>\bis\b|就?是|[为為])|[设設]置?[为為]|改[为為]|等[于於])\s*(?P<explicit>[:：=＝]\s*)?
        | [：:]=?\s* | [=＝]\s*
    )
    """
)
_SCHEME = re.compile(r"(?i)(?:bearer|basic|token)\s+(?=\S)")
_COOKIE_PAIR = re.compile(r"""[a-zA-Z0-9_.-]+=(?:"[^"\r\n]*"|[^\s;，；。]+)""")
_NEXT_COOKIE = re.compile(r";[ \t]*")
# Only exempt descriptions following a copula. Explicit assignments and
# quoted values still count, even when the value is literally "empty".
_PROSE = re.compile(
    r"(?i)(?:to|a|an|the|not|used|stored)\s+\S"
    r"|(?:empty(?:/missing)?|blank|required|optional|missing|invalid|expired|incorrect|correct|too (?:short|long))"
    r"""(?=[.!?]?(?:$|[\s,;"'\x60”’」)，。；！？)]))"""
    r"""|(?:空白?|必填(?:[项項]|字段)?|可选|无效|正确|错误|缺失)(?=$|[的时時则，。；！？、\s,;.!?"'\x60”’」）)])"""
    r"|否|什么|用来|为了"
)
_MARKER = re.compile(r"\[REDACTED(?: PRIVATE KEY)?\](?![a-zA-Z0-9_-])")
_BARE = re.compile(r"""[^\s,;，；。！？、"'\x60＂＇｀“”‘’「」}）】]+""")
_QUOTES = {char: char for char in "\"'\x60＂＇｀"}
_QUOTES.update({"“": "”", "‘": "’", "「": "」"})


def redact_assignments(text):
    """Preserve the original delimiters and mask complete quoted values."""
    scan = text.translate(_NARROW) if _WIDE.search(text) else text
    pieces = []
    cursor = copied = 0
    while match := _ASSIGNMENT.search(scan, cursor):
        cursor = match.end()
        if match["auth"] and (scheme := _SCHEME.match(scan, cursor)):
            cursor = scheme.end()
        if cursor == len(text):
            break
        if match["link"] and not match["explicit"] and _PROSE.match(scan, cursor):
            continue
        if marker := _MARKER.match(text, cursor):
            cursor = marker.end()
            continue
        if match["cookie"] and (pair := _COOKIE_PAIR.match(text, cursor)):
            # A Cookie header can carry several values separated by semicolons.
            start, stop = pair.span()
            while (sep := _NEXT_COOKIE.match(text, stop)) and (pair := _COOKIE_PAIR.match(text, sep.end())):
                stop = pair.end()
            cursor = stop
        elif closer := _QUOTES.get(text[cursor]):
            start = stop = cursor + 1
            # A single forward scan handles escaped quotes and unclosed
            # strings without retrying a long suffix at every possible quote.
            while stop < len(text) and text[stop] != closer:
                stop += 2 if text[stop] == "\\" else 1
            cursor = stop + 1
        elif value := _BARE.match(text, cursor):
            start, cursor = value.span()
            stop = start + len(value.group().rstrip(".!?)]"))
        else:
            continue
        if stop > start:
            pieces.extend((text[copied:start], "[REDACTED]"))
            copied = stop
    if not pieces:
        return text
    pieces.append(text[copied:])
    return "".join(pieces)
