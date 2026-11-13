#!/usr/bin/env python3
"""F02-T04 lexical candidate detector; not a Java parser or proof of no leakage."""
import hashlib
import re
import unicodedata
from pathlib import Path

TOKEN = re.compile(r'''(?P<ws>\s+)|(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)|(?P<quoted>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(?P<word>[^\W\d]\w*|[$_]\w*)|(?P<number>\d[\w.]*)|(?P<symbol>[^\w\s])''', re.UNICODE)


def fingerprint(path):
    return fingerprint_bytes(Path(path).read_bytes())


def fingerprint_bytes(raw):
    s = unicodedata.normalize('NFKC', raw.decode('utf-8'))
    tokens = []
    pos = 0
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if m is None:
            raise ValueError('unrecognized content')
        if m.lastgroup not in ('ws', 'comment'):
            tokens.append(m.group())
        pos = m.end()
    shingles = {tuple(tokens[i:i+5]) for i in range(len(tokens)-4)}
    if not shingles:
        raise ValueError('fewer than five tokens')
    return hashlib.sha256(raw).hexdigest(), shingles


def compare(a, b):
    h1, x = a
    h2, y = b
    overlap = len(x & y)
    jaccard = overlap / len(x | y)
    containment = overlap / min(len(x), len(y))
    return {'exact': h1 == h2, 'jaccard': jaccard, 'containment': containment,
            'candidate': h1 == h2 or jaccard >= .80 or containment >= .90}
