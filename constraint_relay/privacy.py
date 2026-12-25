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
            | (?:-u|--user)(?:[ \t]+|=)(?=(?:\\?["'])?[\w.@%+-]*:(?![/\\]))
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
            | (?P<cookie>(?P<set_cookie>set-)?cookie)|(?P<auth>authorization|x-auth)
        )
        | 密[码碼]|口令|[密秘私][钥鑰]|金鑰|令牌|權杖|验证码|驗證碼
    )
    (?:\\?["'\x60”’」])?\s*
    (?:
        (?:\bis[ \t]+(?:now[ \t]+)?set[ \t]+to\b
           | (?P<link>\bis\b(?:[ \t]+now(?=[ \t]+\S))?|就?是|[为為]|[设設]置?成|改成)
           | [设設]置?[为為]|改[为為]|等[于於])\s*(?P<explicit>[:：=＝]\s*)?
        | [：:]=?\s* | [=＝]\s*
    )
    """
)
_SCHEME = re.compile(r"(?i)(?:bearer|basic|api[-_]?key|key|bot|jwt|negotiate|"
                     r"(?P<params>token|digest|oauth|aws4-hmac-sha256))"
                     r"(?:[ \t]+|[ \t]*\r?\n[ \t]*)(?=\S)")
# Scan runs between escapes, stopping even a truncated field at its line end.
_HEADER_STRING = r'"[^"\\\r\n]*(?:\\[^\r\n][^"\\\r\n]*)*"?'
_AUTH_PAIR = re.compile(rf"""[\w-]+[ \t]*=[ \t]*(?:{_HEADER_STRING}|[^\s,"'\x60]+)""")
_NEXT_AUTH = re.compile(r",[ \t]*")
# Empty cookies can precede additional pairs. Leave a surrounding shell
# quote intact without splitting a value at an internal apostrophe.
_COOKIE_PAIR = re.compile(rf"""[\w$.-]+[ \t]*=[ \t]*(?:{_HEADER_STRING}"""
                          r"""|[^\s;，；。]*?(?=[;，；。]|["'\x60]?(?:\s|\Z)))""")
_NEXT_COOKIE = re.compile(r"[ \t]*;[ \t]*")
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
_BLOCK = re.compile(r"(?:[|>](?:[1-9][+-]?|[+-][1-9]?)?|\[REDACTED\])[ \t]*(?:#[^\r\n]*)?(?=\r|\n|$)")
_INDENT = re.compile(r"[ \t]*(?:-[ \t]+)?")
_LINE = re.compile(r"\r\n?|\n")
_NEW_DIRECTIVE = re.compile(r"(?:never|do not|don['’]t|avoid)\s+[a-z]|(?:不要|禁止|请勿|不得|先别)\S", re.I)
_END_JSON = re.compile(r'[\t ]*(?:[}\]](?=$|[\s,}\]])|,[\t ]*"[\w-]+"[\t ]*:)')


def _block_end(text, field, after):
    """Keep a YAML block private, including indented tails of v0.7 markers."""
    start = field
    while start and text[start-1] not in "\r\n":
        start -= 1
    indent = _INDENT.match(text, start).end() - start
    pos = stop = after
    while newline := _LINE.match(text, pos):
        start = newline.end()
        end = _LINE.search(text, start)
        pos = end.start() if end else len(text)
        line = text[start:pos]
        if line.strip():
            if len(line) - len(line.lstrip()) <= indent:
                break
            stop = pos
    return stop


def _escaped_end(text, start):
    """A double-quoted argument inside a JSON string has escaped delimiters.

    One slash before a quote closes the argument. Three represent a quote
    inside it, with groups of four adding literal backslashes in either case.
    """
    pos = start
    while pos < len(text) and text[pos] not in "\r\n":
        slash = pos
        while pos < len(text) and text[pos] == "\\":
            pos += 1
        if pos == len(text) or text[pos] in "\r\n":
            break
        if text[pos] == '"':
            if (pos - slash) % 4 == 1:
                return pos - 1
            if (pos - slash) % 2 == 0:
                break
        pos += 1
    return pos


def redact_assignments(text):
    """Preserve the original delimiters and mask complete quoted values."""
    if "://" in text and "@" in text:
        text = _USERINFO.sub("://[REDACTED]@", text)
    scan = text.translate(_NARROW) if _WIDE.search(text) else text
    pieces = []
    cursor = copied = brace_checked = 0
    while match := _ASSIGNMENT.search(scan, cursor):
        cursor = match.end()
        if _LINE.search(scan, match.start(), cursor) and _NEW_DIRECTIVE.match(scan, cursor):
            continue
        pairs = scheme = None
        if match["auth"] and (scheme := _SCHEME.match(scan, cursor)):
            if _LINE.search(scan, cursor, scheme.end()) and _NEW_DIRECTIVE.match(scan, scheme.end()):
                cursor = scheme.end()
                continue
            cursor = scheme.end()
            if scheme["params"]:
                pairs, separator = _AUTH_PAIR, _NEXT_AUTH
        elif match["cookie"]:
            pairs, separator = _COOKIE_PAIR, _NEXT_COOKIE
        if cursor == len(text):
            break
        if match["link"] and not match["explicit"] and _PROSE.match(scan, cursor):
            continue
        marker = _MARKER.match(text, cursor)
        closer = "}" if match["password"] and text[cursor] == "{" else _QUOTES.get(text[cursor])
        if (match[0].rstrip().endswith(":") and (block := _BLOCK.match(text, cursor))
                and (stop := _block_end(text, match.start(), block.end())) > block.end()):
            start = cursor
            cursor = stop
        elif marker and match["auth"] and not scheme and text[marker.end():marker.end()+1] in (" ", "\t"):
            # Older versions sometimes removed the scheme but left its
            # value in place. Do not trust any remaining header parameters.
            end = _LINE.search(text, marker.end())
            start = cursor
            cursor = stop = end.start() if end else len(text)
        elif (marker and match["password"] and cursor >= brace_checked
              and text[marker.end():marker.end()+1] in (";", ",")):
            # A partial mask can have swallowed an ODBC opening brace.
            # Check each line only once, even for many adjacent markers.
            end = _LINE.search(text, marker.end())
            brace_checked = end.start() if end else len(text)
            last = text.rfind("}", marker.end(), brace_checked)
            if last == -1:
                cursor = marker.end()
                continue
            start = cursor
            cursor = stop = last + 1
        elif pairs and (pair := marker or pairs.match(text, cursor)):
            # Set-Cookie has one pair followed by attributes, unlike Cookie.
            start, stop = pair.span()
            while (not match["set_cookie"] and (sep := separator.match(text, stop))
                   and (pair := pairs.match(text, sep.end()))):
                stop = pair.end()
            cursor = stop
        elif marker:
            cursor = marker.end()
            continue
        elif text.startswith('\\"', cursor):
            start = cursor + 2
            stop = _escaped_end(text, start)
            cursor = stop + (2 if text.startswith('\\"', stop) else 0)
        elif closer:
            # The last quote in {"quote":"... DB_PASS="} or the end of a
            # shell header is not the beginning of a multiline field.
            if ((closer == '"' and _END_JSON.match(text, cursor + 1))
                    or (match["auth"] and match.start() and text[match.start()-1] == closer
                        and text[cursor+1:cursor+2].isspace())):
                continue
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
