"""Plaintext credential assignments in otherwise unstructured user text."""
import re


# Fold full-width ASCII only for matching. This mapping is one-to-one, so
# offsets still refer to the original text, including its punctuation.
_WIDE = re.compile(r"[Ａ-Ｚａ-ｚ＿－＂＇｀]")
_NARROW = {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}

# Start at the literal separator, never retry a run of scheme characters.
# Restrict @ to the authority. A lone username may itself be a token.
_USERINFO = re.compile(r"""(?<=[a-zA-Z0-9])://[^\s/?#\\<>"\x60，；。]+@""")

# Match the field and separator independently of the value. In particular,
# whitespace must never backtrack into a value or around a redaction marker.
# Allow environment prefixes (DB_PASSWORD) and adjacent Chinese prose, but
# never treat an unqualified "key" or a suffix like "monkey" as a credential.
_ASSIGNMENT = re.compile(
    r"""(?ix)
    # Options take an argument on the same line. Only match -u with a
    # credential pair, never an ordinary username or a script path.
    (?=[/-])(?P<cli>
        /:_authToken[ \t]+(?=\S)
        | (?<!\S)(?:
            --(?:password|passwd|api-key|client-secret|(?:access-|auth-)?token)
            (?:=(?=\S)|[ \t]+(?=[^\s=:-])(?!(?:is|to|for|as|and|or|on|with|option|flag)[ \t]))
            | (?:-u|--user)(?:[ \t]+|=)(?=["']?[\w.@%+-]*:(?![/\\]))
        )
    )
    | \b(?:set|change|reset)[ \t]+(?:(?:the|my|your)[ \t]+)?
      (?:password|passcode|passphrase|api[_ -]?key|access[_ -]?token)[ \t]+to[ \t]+(?=\S)
      (?!(?:be|expire)[ \t])
    | (?:
        # Avoid trying every English field at each character of CJK prose.
        (?<![a-z0-9])(?=[a-z])(?:
            (?:api|access|private|secret|auth)[_ -]?key(?:[_ -]?id)?
            | (?:access|refresh|auth|api|session|id|bearer)[_ -]?token
            | (?:client|api)[_ -]?secret
            | (?P<password>password|passwd|pwd)|passphrase|passcode|token|secret
            | (?P<env>pgpassword|rediscli_auth|db_pass)|accountkey|(?:secret|shared)accesskey
            | (?P<cookie>(?P<set_cookie>set-)?cookie)|(?P<auth>authorization)
        )
        | 密[码碼]|口令|[密秘私][钥鑰]|金鑰|令牌|權杖|验证码|驗證碼
    )
    ["'\x60”’」]?\s*
    (?:
        (?:\bis[ \t]+(?:now[ \t]+)?set[ \t]+to\b
           | (?P<link>\bis\b(?:[ \t]+now(?=[ \t]+\S))?|就?是|[为為]|[设設]置?成|改成)
           | [设設]置?[为為]|改[为為]|等[于於])\s*(?P<explicit>[:：=＝]\s*)?
        | [：:]=?\s* | [=＝]\s*
    )
    """
)
_SCHEME = re.compile(r"(?i)(?:bearer|basic|api[-_]?key|key|bot|jwt|negotiate|"
                     r"(?P<params>token|digest|oauth|aws4-hmac-sha256))\s+(?=\S)")
# Scan runs between escapes, stopping even a truncated field at its line end.
_HEADER_STRING = r'"[^"\\\r\n]*(?:\\[^\r\n][^"\\\r\n]*)*"?'
_AUTH_PAIR = re.compile(rf"""[\w-]+[ \t]*=[ \t]*(?:{_HEADER_STRING}|[^\s,"'\x60]+)""")
_NEXT_AUTH = re.compile(r",[ \t]*")
# Empty cookies can precede additional pairs. Leave a surrounding shell
# quote intact without splitting a value at an internal apostrophe.
_COOKIE_PAIR = re.compile(rf"""[\w$.-]+[ \t]*=[ \t]*(?:{_HEADER_STRING}"""
                          r"""|[^\s;，；。]*?(?=[;，；。]|["'\x60]?(?:\s|\Z)))""")
_NEXT_COOKIE = re.compile(r";[ \t]*")
# Only exempt descriptions in prose. Explicit assignments and
# quoted values still count, even when the value is literally "empty".
_PROSE = re.compile(
    r"(?i)(?:to|a|an|the|not|used|stored)\s+\S"
    r"|(?:empty(?:/missing)?|blank|required|optional|missing|set|valid|invalid|expired|"
    r"incorrect|correct|too (?:short|long))"
    r"""(?=[.!?]?(?:$|[\s,;"'\x60”’」)，。；！？)]))"""
    r"""|(?:空白?|必填(?:[项項]|字段)?|可选|无效|正确|错误|缺失)(?=$|[的时時则，。；！？、\s,;.!?"'\x60”’」）)])"""
    r"|否|什么|用来|为了"
)
_MARKER = re.compile(r"\[REDACTED(?: PRIVATE KEY)?\](?![a-zA-Z0-9_-])")
_BARE_END = re.compile(r"""[\s,;，；。！？、"'\x60＂＇｀“”‘’「」}）】]""")
_ARG_END = re.compile(r"""[\r\n]|(?<!\\)[\s;，；。！？、"'\x60＂＇｀“”‘’「」]""")
_QUERY_END = re.compile(r"""[\s&#，；。！？、"'\x60＂＇｀“”‘’「」}）】]""")
_QUOTES = {char: char for char in "\"'\x60＂＇｀"}
_QUOTES.update({"“": "”", "‘": "’", "「": "」"})


def redact_assignments(text):
    """Preserve the original delimiters and mask complete quoted values."""
    if "://" in text and "@" in text:
        text = _USERINFO.sub("://[REDACTED]@", text)
    scan = text.translate(_NARROW) if _WIDE.search(text) else text
    pieces = []
    cursor = copied = 0
    while match := _ASSIGNMENT.search(scan, cursor):
        cursor = match.end()
        pairs = None
        if match["auth"] and (scheme := _SCHEME.match(scan, cursor)):
            cursor = scheme.end()
            if scheme["params"]:
                pairs, separator = _AUTH_PAIR, _NEXT_AUTH
        elif match["cookie"]:
            pairs, separator = _COOKIE_PAIR, _NEXT_COOKIE
        if cursor == len(text):
            break
        if match["link"] and not match["explicit"] and _PROSE.match(scan, cursor):
            continue
        if marker := _MARKER.match(text, cursor):
            cursor = marker.end()
            continue
        closer = "}" if match["password"] and text[cursor] == "{" else _QUOTES.get(text[cursor])
        if pairs and (pair := pairs.match(text, cursor)):
            # Set-Cookie has one pair followed by attributes, unlike Cookie.
            start, stop = pair.span()
            while (not match["set_cookie"] and (sep := separator.match(text, stop))
                   and (pair := pairs.match(text, sep.end()))):
                stop = pair.end()
            cursor = stop
        elif closer:
            # Scan once, including doubled quotes and ODBC's escaped }}.
            start = stop = cursor + 1
            while stop < len(text):
                if text[stop] == closer:
                    if not text.startswith(closer, stop + 1):
                        break
                    stop += 2
                else:
                    stop += 2 if text[stop] == "\\" and closer != "}" else 1
            cursor = stop + 1
        else:
            boundary = _ARG_END if match["cli"] or match["env"] else _BARE_END
            if match.start() and scan[match.start() - 1] in "?&":
                boundary = _QUERY_END
            start = cursor
            end = boundary.search(text, start)
            cursor = stop = end.start() if end else len(text)
            if boundary is not _ARG_END and not (end and end[0] in "&#"):
                stop = start + len(text[start:stop].rstrip(".!?)]"))
        if stop > start:
            pieces.extend((text[copied:start], "[REDACTED]"))
            copied = stop
    if not pieces:
        return text
    pieces.append(text[copied:])
    return "".join(pieces)
