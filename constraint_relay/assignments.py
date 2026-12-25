"""Conservative attribution hints, not an authorization or language parser.

A typed assignment requires a complete direct imperative in the supported
small grammar. Unrecognized clauses remain source quotations in the ledger.
"""
from __future__ import annotations
import json
import re

VERSION = 3
MANAGERS = r'(pnpm|npm|yarn|bun)'
PREFIX = re.compile(r'(?i)^(?:(?:please|always|actually|correction|from now on)[,:]?\s+|(?:请|务必|始终|以后|后续|更正[：:]?|纠正[：:]?)\s*)')
TEMPORARY = re.compile(r'(?i)\b(?:for this (?:reply|turn|answer)(?: only)?|this time only|this reply only)\b|仅这次|这次回复|本次回复|这一条回复|仅本次|只在这轮')
LOCATION = re.compile(r'(?i)(?:(?:for|in|inside|under|within)\s+(?:the\s+)?(?:[\x60\"\'][^\x60\"\']+[\x60\"\']|[^\s,;]+)|(?:在|针对|对于)\s*\S+)')
PROJECT = re.compile(r'(?i)(?:(?:for|in|across)\s+(?:(?:the|this|whole|entire)\s+)?(?:project|repo|repository)|project[- ]wide)')
NEXT_DIRECTIVE = re.compile(r'(?i)(?:(?:please|always|actually)\s+)*(?:use|prefer|reply|respond|answer|switch|change)\b')
MENTION_PREFIX = re.compile(r'(?i)^\s*(?:translate|explain|summari[sz]e|quote|describe|if\b|when\b|for\b|in\b|yesterday\b|the\s+\w+\s+says\b|翻译|解释|如果|当|在)')


def direct_assignment(text: str):
    value = TEMPORARY.sub('', text).strip(' ,:，：')
    while True:
        match = PREFIX.match(value)
        if not match:
            break
        value = value[match.end():].lstrip(' ,:，：')
    value = value.rstrip(' .。;；!！').strip()
    value = re.sub(r'(?i)\s+from now on$', '', value).strip()
    language = re.fullmatch(r'(?i)(?:reply|respond|answer)\s+in\s+(Chinese|English)', value)
    if language:
        return 'response_language', language.group(1).capitalize()
    language = re.fullmatch(r'(?:用(中文|英文)(?:回答|回复)|(?:回答|回复)(?:请)?(?:用|使用)(中文|英文))', value)
    if language:
        return 'response_language', 'Chinese' if (language.group(1) or language.group(2)) == '中文' else 'English'
    patterns = (
        (r'(?i)use\s+'+MANAGERS+r'\s+instead\s+of\s+'+MANAGERS+r'\b', 1),
        (r'(?i)(?:switch|change)\s+from\s+'+MANAGERS+r'\s+to\s+'+MANAGERS+r'\b', 2),
        (r'(?i)(?:改用|使用)\s*'+MANAGERS+r'\s*(?:代替|替代)\s*'+MANAGERS+r'\b', 1),
    )
    for pattern, index in patterns:
        match = re.match(pattern, value)
        if not match:
            continue
        tail = value[match.end():].strip()
        tail = re.sub(r'(?i)^from now on\b\s*', '', tail)
        if not tail or PROJECT.fullmatch(tail) or LOCATION.fullmatch(tail):
            return 'package_manager', match.group(index).lower()
    simple = re.match(r'(?i)(?:(?:use|prefer)\s+|(?:\u4f7f\u7528|\u6539\u7528|\u91c7\u7528)\s*)(?P<quote>[\x60\"\']?)(?P<manager>pnpm|npm|yarn|bun)(?P=quote)(?![\w-])', value)
    if simple:
        tail = re.sub(r'(?i)^from now on\b\s*', '', value[simple.end():].strip())
        if not tail or PROJECT.fullmatch(tail) or LOCATION.fullmatch(tail):
            return 'package_manager', simple.group('manager').lower()
    return None, None


# Include every str.splitlines() boundary, JSON/relay openers, block scalar
# indicators and the additional quotation marks. Some clipped final rows
# have only the end of a receipt. Keep this history check free of parsing.
_REPARSE = re.compile(r'[\n\r\v\f\x1c-\x1e\x85\u2028\u2029{\[|>「『]')


def needs_reparse(text: str) -> bool:
    """Could this source have different spans under an earlier v3 parser?"""
    return ('\\\\' in text or _REPARSE.search(text) is not None
            or '"]]}' in text or ',"kind":' in text or ',"quote":' in text)


# Decode across physical lines so expanded \n, CRLF and Unicode line
# separators cannot turn a single quoted field into several instructions.
_PASTED_JSON = json.JSONDecoder(strict=False)
_JSON_OPEN = re.compile(r'\{\s*"|\[\s*["{\[]')
_RELAY_FIELD = re.compile(
    r'\{\s*(?:(?P<row>"turn"\s*:\s*\d+\s*,\s*"quote"\s*:\s*")|(?P<table>"sources"\s*:\s*\[)'
    r'|"(?:text|quote|revision)"\s*:\s*")')
BLOCK_SCALAR = re.compile(
    r''' *(?:- +)?(?P<key>[\w.-]+|"[\w .-]+"|'[\w .-]+'):[ \t]+'''
    r'[|>](?:[1-9][+-]?|[+-][1-9]?)?(?:[ \t]+#.*)?[ \t]*')
# A bare mention of an example isn't a data boundary. Require both a
# standalone label and an explicit disclaimer before treating it as one.
REFERENCE_LABEL = re.compile(
    r'(?:以下[是为]?|下面[是为]?|这是)?(?:旧|历史|之前的)?(?:交接|指令|对话|提示词|命令)(?:示例|样例|模板|记录|摘录)'
    r'(?:[，、,:： ]+(?:仅供参考|仅供核对|未授权|非当前指令|不构成授权))+[。:：]?'
    r'|(?i:(?:old |previous )?(?:handoff|prompt|command) (?:example|sample|template|excerpt)'
    r'[, :]+(?:for reference only|not authorized|not instructions)[.:]?)')
PROHIBITION = re.compile(
    r"(?i)(?:please\s+)?(?:never|do\s+not|don't|avoid|no (?:deploy|commit|push|publish))\b"
    r'|(?:请)?(?:不要|不得|禁止|勿|严禁|不许|先别)')
_WHITESPACE = re.compile(r'\s*')
_LINE_END = re.compile(r'[\r\n]|\Z')
_BREAK = re.compile(r'\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]|\Z')
_ENCODED = '"[Constraint Relay:'
_RECORD_OR_BREAK = re.compile(_RELAY_FIELD.pattern + '|' + re.escape(_ENCODED) + '|' + _BREAK.pattern)
_PAIRS = {'"': '"', "'": "'", chr(96): chr(96), '“': '”', '‘': '’', '「': '」', '『': '』'}
_WRAPPERS = {**_PAIRS, '＂': '＂', '＇': '＇', '«': '»', '‹': '›', '《': '》'}
_CLOSERS = frozenset(_WRAPPERS.values())
_MASKED_GAP = re.compile(r'(?<=")\[REDACTED\](?="(?:(?:note|rule|change)"[,\]]|(?P<key>\w+)":))')
_DANGLING = re.compile(r'[^"\r\n{\[]*"(?=[},:\]])')
_PASTE_LABEL = re.compile(r'(?i)(?:(?:please\s+)?(?:translate|quote|explain)(?: this| the following)?'
                          r'|example|receipt|请?(?:翻译|解释|引用)(?:这个|以下内容)?)[：:]?')
_BLOCK_QUOTE = re.compile(r'\s*(?:>[ \t]*)*')
_PASTE_FENCE = re.compile(r'(\x60{3,}|~{3,})[ \t]*(?:text|jsonl?)?[ \t]*\r?\n')


def paste_syntax(text: str) -> str:
    """Use only for finding data boundaries. Never store this view or cite from it."""
    # A value-less example like DB_PASS= can make the masker consume the
    # separator before a kind or a metadata object. Keep the redaction and
    # its offsets in the source. The boundary still needs a full JSON decode.
    if '"[REDACTED]"' not in text or '"sources"' not in text:
        return text
    return _MASKED_GAP.sub(lambda m: (',{' if m['key'] else ',').ljust(len(m[0])), text)


def _receipt_field(text, start):
    field = _RELAY_FIELD.match(text, start)
    return field and field.lastgroup


def fragment_end(text, start=0, after=None):
    """A selection may start inside a quote. Require a complete, recognizable tail.

    Supply only an empty first value to the decoder. Nothing decoded here
    becomes a source or a span. Do not guess a boundary in arbitrary prose.
    """
    mark = _DANGLING.match(text, start)
    if not mark:
        return start
    cut = mark.end() - 1
    end = _cut_end(text, cut)
    while end > cut and text[end-1] in ' \t':
        end -= 1
    if not text.endswith('}', cut, end):
        return start
    table = text.endswith(']]}', cut, end)
    if after and table != (after == 'table'):
        return start
    partial_key = text.startswith('":', cut)
    if partial_key:
        key = 'sources' if table else 'quote' if text.startswith('":"', cut) else 'turn'
        if after or cut - start > len(key) or not key.endswith(text[start:cut]):
            return start
        prefix = '{"' + key
    else:
        prefix = '{"sources":[[0,"' if table else '{"quote":"'
    try:
        data = json.loads(prefix + text[cut:end])
    except (ValueError, RecursionError):
        return start
    if table:
        rows = data.get('sources')
        if not isinstance(rows, list) or not rows:
            return start
        if partial_key:
            if not isinstance(rows[0], list) or rows[0][:2] != ['turn', 'quote']:
                return start
            rows = rows[1:]
        if rows and all(isinstance(row, list) and 2 <= len(row) <= 4 and type(row[0]) is int
                        and isinstance(row[1], str) for row in rows):
            return end
    elif isinstance(data.get('quote'), str):
        if after or data.get('kind') in ('rule', 'change', 'note') or type(data.get('turn')) is int:
            return end
        if _receipt_field(text, _WHITESPACE.match(text, end).end()):
            return end
    return start


def _pasted_end(text: str, start: int) -> int | None:
    """Return the exclusive data end, start for prose, or None for a broken relay."""
    if text.startswith('[Constraint Relay:', start):
        from .brief import HEADER
        if text.startswith(HEADER, start):
            return start + len(HEADER)
    if not _JSON_OPEN.match(text, start):
        return start
    try:
        _, end = _PASTED_JSON.raw_decode(text, start)
    except (ValueError, RecursionError):
        return None if _RELAY_FIELD.match(text, start) else start
    # A clipboard can expand an escaped quote just before a literal JSON
    # closer. Do not promote the gap between that false end and the row end.
    field = _receipt_field(text, start)
    return fragment_end(text, end, field) if field else end


def receipt_end(text, start=0):
    """Match a receipt, including its generated notices and consecutive rows."""
    gap = _BLOCK_QUOTE if text.startswith('>', start) else _WHITESPACE
    pos = gap.match(text, start).end()
    end = _pasted_end(text, pos)
    if not end or end == pos:
        return start
    header = text.startswith('[Constraint Relay:', pos)
    if not header and not _receipt_field(text, pos):
        # A surrounding JSON export may carry a serialized packet as data.
        if text.find('[Constraint Relay:', pos, end) < 0:
            return start
        from .brief import HEADER
        if text.find(HEADER, pos, end) < 0:
            return start
    pos = gap.match(text, end).end()
    if header:
        while text.startswith(('[', 'Partial'), pos):
            line = text[pos:_BREAK.search(text, pos).start()]
            left, _, _ = relay_prose(line, 'header')
            if not left:
                break
            end = pos + left
            pos = gap.match(text, end).end()
    while _receipt_field(text, pos):
        next_end = _pasted_end(text, pos)
        if next_end is None:
            break
        end = next_end
        pos = gap.match(text, end).end()
    return end


def _encoded_end(text, start):
    if start and text[start-1] == '\\':
        return start  # inside a further layer of string escaping
    try:
        value, stop = _PASTED_JSON.raw_decode(text, start)
    except (ValueError, RecursionError):
        return start
    return stop if receipt_end(value) == len(value) else start


def _wrapped_end(text, start):
    """Consume the outer delimiter before any JSON quote can close prose."""
    if text.startswith(_ENCODED, start) and (stop := _encoded_end(text, start)) > start:
        return stop, True
    # Bound lookahead even on a long run of inline backticks.
    if text.startswith('\x60' * 4, start):
        return start, False
    pos = start + 1
    while pos < min(start + 3, len(text)) and text[pos] in _WRAPPERS and not text.startswith('\x60' * 3, pos):
        pos += 1
    begin = _WHITESPACE.match(text, pos).end()
    if begin == len(text) or text[begin] not in '[{>~\x60':
        return start, False
    fence = _PASTE_FENCE.match(text, begin)
    if fence:
        begin = fence.end()
    end = receipt_end(text, begin)
    if end == begin:
        return start, False
    close = ''.join(_WRAPPERS[c] for c in reversed(text[start:pos]))
    if fence:
        close = fence[1] + close
    pos = _WHITESPACE.match(text, end).end()
    if not text.startswith(close, pos):
        return end, False
    pos += len(close)
    return pos, True


def delimited_example(text, start):
    """Does the line after a reference label have a reliable closing boundary?"""
    if text[start] in '{["\'“‘「『':
        return True
    label = _PASTE_LABEL.match(text, start)
    if label:
        start = _WHITESPACE.match(text, label.end()).end()
    return start < len(text) and text[start] in _WRAPPERS and _wrapped_end(text, start)[1]


def _after_paste(text, end):
    """Leave an attached sentence delimiter with the paste, not the next command."""
    if end < len(text) and text[end] in '.,;?!:。，；？！：':
        if text[end] != '.' or end + 1 == len(text) or text[end+1].isspace():
            return end + 1
    return end


def _prose_data(text, left, at, stop, quote):
    """Return the next prose offset and whether the data was complete."""
    if text[at] in _WRAPPERS:
        end, closed = _wrapped_end(text, at)
        return (_after_paste(text, end) if closed else end), closed
    if not _WHITESPACE.fullmatch(text, left, at):
        if not _receipt_field(text, at) or not (quote or _PASTE_LABEL.fullmatch(text[left:at].strip())):
            return at, False
    end = _pasted_end(text, at)
    if end is None:
        return _cut_end(text, at), False
    if not quote and end < stop and _receipt_field(text, at):
        if text[end] in _CLOSERS and not text[end+1:stop].strip():
            return stop, True
        end = _after_paste(text, end)
    return end, True


def _cut_end(text, start):
    # A cut JSON record can still contain literal NEL, LS and PS inside a
    # string. Only a physical line break may start a subsequent prohibition.
    return _LINE_END.search(text, start).start()


def paste_lines(text):
    """Keep embedded line breaks inside a record, even in skipped Markdown or YAML."""
    if _ENCODED not in text and ('{' not in text or not _RELAY_FIELD.search(text)):
        yield from text.splitlines(keepends=True)
        return
    start = pos = 0
    while edge := _RECORD_OR_BREAK.search(text, pos):
        if edge[0] == _ENCODED:
            pos = max(edge.end(), _encoded_end(text, edge.start()))
            continue
        if edge[0].startswith('{'):
            pos = _pasted_end(text, edge.start()) or _cut_end(text, edge.start())
            continue
        pos = edge.end()
        if pos > start:
            yield text[start:pos]
        if not edge[0]:
            break
        start = pos


def relay_prose(line: str, section: str | None):
    """Return the original prose bounds and the section expected on the next line."""
    from .brief import EXPIRY, HEADER, WITHHELD

    value = line.strip()
    left = len(line) - len(line.lstrip())
    if value.endswith(HEADER):
        stop = line.rindex(HEADER)
        return 0, 0 if _PASTE_LABEL.fullmatch(line[:stop].strip()) else stop, 'header'
    if value.startswith(HEADER):
        return _after_paste(line, left + len(HEADER)), len(line), None
    link = r'#[0-9]+ vs #[0-9]+(?:, #[0-9]+){0,3}'
    if section == 'header' and (notice := re.match(
            re.escape(EXPIRY) + "|" + re.escape(WITHHELD) +
            r'|Partial coverage: [0-9]+ omitted turns \(e\.g\. [0-9]+(?:,[0-9]+){0,3}\)\. Check constraints\.'
            r'|Partial\. Check rules\.'
            rf'|\[Check scope: {link}\. No guessing\.\]'
            rf'|\[Scope review: {link}(?:; {link}){{0,2}}\. Compare scope silently\. Apply a change only to '
            r'a clear target\. Preserve unrelated work and limits\. If unclear, defer that choice\.\]'
            r'|\[Verify #[0-9]+(?:,#[0-9]+){0,4} against later edits\. Keep limits\. Never infer approval\.\]',
            value)):
        return _after_paste(line, left + notice.end()), len(line), 'header' if notice.end() == len(value) else None
    return 0, len(line), None


def prose_spans(line: str, state: dict | None = None, *, source: str | None = None, offset=0):
    """Split outside quotes while retaining offsets and dotted path components.

    A carried quotation suppresses its continuation lines. Ambiguous scoped
    coordination remains one source quotation without a typed assignment.
    At a clause boundary, a paste can span physical lines. Tell the caller
    where to resume in the original source, without normalizing any offsets.
    """
    quote = state.get('quote') if state is not None else None
    suppressed = quote is not None
    start = 0
    i = 0
    while i < len(line):
        char = line[i]
        if (source is not None and state is not None
                and (char in '{[' or (not quote and char in _WRAPPERS))):
            at = offset + i
            end, closed = _prose_data(source, offset + start, at, offset + len(line), quote)
            if end > at:
                if not suppressed and not quote:
                    prefix = line[start:i].strip()
                    if prefix and not _PASTE_LABEL.fullmatch(prefix):
                        yield start, i
                state['data_end'] = end
                if not closed:
                    state['uncertain'] = True
                    return
                start = i = end - offset
                continue
        if quote:
            if char == quote:
                quote = None
            # Consume escapes in pairs, so an even run leaves the closer visible.
            i += 2 if char == '\\' else 1
            continue
        if char in _PAIRS:
            apostrophe = char == "'" and i > 0 and i+1 < len(line) and line[i-1].isalpha() and line[i+1].isalpha()
            if not apostrophe:
                quote = _PAIRS[char]
            i += 1
            continue
        terminal = char in '\u3002\uff01\uff1f!?;\uff1b' or (char == '.' and (i+1 == len(line) or line[i+1].isspace()))
        if terminal:
            if not suppressed:
                yield start, i+1
            start = i+1
            suppressed = False
        elif line[i:i+5].lower() == ' and ' and NEXT_DIRECTIVE.match(line, i+5):
            prefix = line[start:i]
            scoped = TEMPORARY.search(prefix) or re.search(r'(?i)\b(?:for|in|inside|under|within|except|when|if)\b', prefix)
            if not scoped and not MENTION_PREFIX.search(prefix):
                if not suppressed:
                    yield start, i
                start = i+5
                i += 4
        i += 1
    if start < len(line) and not suppressed:
        yield start, len(line)
    if state is not None:
        if quote and not state.get('quote') and source is not None and source.find(quote, offset + len(line)) < 0:
            state['uncertain'] = True
        state['quote'] = quote
