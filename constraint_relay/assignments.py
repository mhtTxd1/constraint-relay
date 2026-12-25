"""Conservative attribution hints, not an authorization or language parser.

A typed assignment requires a complete direct imperative in the supported
small grammar. Unrecognized clauses remain source quotations in the ledger.
"""
from __future__ import annotations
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


def relay_prose(line: str, section: str | None):
    """Return the original prose bounds and the section expected on the next line."""
    from .brief import EXPIRY, HEADER

    value = line.strip()
    left = len(line) - len(line.lstrip())
    if value.endswith(HEADER):
        return 0, line.rindex(HEADER), 'header'
    if value.startswith(HEADER):
        return left + len(HEADER), len(line), None
    link = r'#[0-9]+ vs #[0-9]+(?:, #[0-9]+){0,3}'
    if section == 'header' and (notice := re.match(
            re.escape(EXPIRY) +
            r'|Partial coverage: [0-9]+ omitted turns \(e\.g\. [0-9]+(?:,[0-9]+){0,3}\)\. Check constraints\.'
            r'|Partial\. Check rules\.'
            rf'|\[Check scope: {link}\. No guessing\.\]'
            rf'|\[Scope review: {link}(?:; {link}){{0,2}}\. Compare scope silently\. Apply a change only to '
            r'a clear target\. Preserve unrelated work and limits\. If unclear, defer that choice\.\]'
            r'|\[Verify #[0-9]+(?:,#[0-9]+){0,4} against later edits\. Keep limits\. Never infer approval\.\]',
            value)):
        return left + notice.end(), len(line), 'header' if notice.end() == len(value) else None
    if section in ('header', 'quotes') and re.match(r'\{"turn":[1-9][0-9]*,"quote":"', value):
        import json
        try:
            _, end = json.JSONDecoder().raw_decode(value)
        except (ValueError, RecursionError):
            # JSON may contain Unicode line separators, but never a literal CR/LF
            # inside a string. Isolate an actual cut-off record from later prose.
            return 0, len(line), 'truncated' if line.endswith(('\r', '\n')) else None
        return left + end, len(line), 'quotes' if end == len(value) else None
    return 0, len(line), None


def prose_spans(line: str, state: dict | None = None):
    """Split outside quotes while retaining offsets and dotted path components.

    A carried quotation suppresses its continuation lines. Ambiguous scoped
    coordination remains one source quotation without a typed assignment.
    """
    quote = state.get('quote') if state is not None else None
    suppressed = quote is not None
    start = 0
    i = 0
    pairs = {'"': '"', "'": "'", chr(96): chr(96), '\u201c': '\u201d', '\u2018': '\u2019'}
    while i < len(line):
        char = line[i]
        if quote:
            if char == quote:
                quote = None
            # Consume escapes in pairs, so an even run leaves the closer visible.
            i += 2 if char == '\\' else 1
            continue
        if char in pairs:
            apostrophe = char == "'" and i > 0 and i+1 < len(line) and line[i-1].isalpha() and line[i+1].isalpha()
            if not apostrophe:
                quote = pairs[char]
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
        state['quote'] = quote
