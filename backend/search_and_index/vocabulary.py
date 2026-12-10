"""Key terms of a passage: technical words, names and acronyms, ranked by frequency.

Used to title transcript chapters that have no slide title. (Feeding course terms
to Whisper as hotwords was tried and removed: see aural_engine.transcribe_audio.)
"""

import re
from collections import Counter

_SHORT = set("a an and are as at be by do for from go he i if in is it its me my no not of on or so the to up us we you".split())

# Common long English words that are never worth a place in the prompt.
_COMMON = set("""
about above according actually after again against almost already also although always among another answer
anything around because become before being below between both bring called cannot change chapter class
clearly common consider could course different during each early either enough especially every everything
example examples exercise following found further general given going great group having however important
include including information instead into itself large later learning least lecture lectures little looking
lower makes many maybe means might more most much must never next notes nothing number numbers often other
others otherwise over page part people perhaps place point points possible problem problems question questions
quite rather really reason result results right same second section several should show shown shows similar
simple since slide slides small something sometimes still such summary system take than that their them then
there therefore these they thing things think this those though three through time together topic total
under until upon used useful using usually value values various very want week well were what when where
whether which while whole will with within without work would write written year your zero first second third
introduction overview review today definition definitions note remember recall method methods approach
""".split())

_TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9\-']*[A-Za-z0-9]")
MAX_TERMS = 40
MAX_CHARS = 600  # Whisper's prompt holds about 224 tokens; stay well inside it


def _is_candidate(word):
    if word.lower() in _COMMON or word.lower() in _SHORT:
        return False
    if word.isupper() and 2 <= len(word) <= 5 and word.isalpha():   # acronyms: SVD, LSTM
        return True
    if word.isupper():                                     # slide titles in capitals: LOOPS, STRINGS
        word = word.lower()
    if len(word) < 4:
        return False
    if any(c.isdigit() for c in word) or '-' in word:    # word2vec, k-means
        return True
    if word[0].isupper() and word[1:].islower() and len(word) >= 5:  # names: Bayes, Fourier
        return True
    return len(word) >= 8                                  # long words: eigenvalue, regularisation


def extract_terms(texts, limit=MAX_TERMS, max_chars=MAX_CHARS):
    """Return up to `limit` terms, most frequent first, joined length under `max_chars`."""
    counts = Counter()
    spelling = {}
    for text in texts:
        for match in _TOKEN.finditer(text or ""):
            word = match.group(0).strip("-'")
            if not _is_candidate(word):
                continue
            key = word.lower()
            counts[key] += 1
            # Keep the spelling the course uses most (acronyms upper, names capitalised)
            spelling.setdefault(key, Counter())[word] += 1

    terms, used = [], 0
    # A term must appear twice unless the course has very little text
    min_count = 2 if sum(counts.values()) > 200 else 1
    for key, n in counts.most_common():
        if n < min_count or len(terms) >= limit:
            break
        word = spelling[key].most_common(1)[0][0]
        if used + len(word) + 2 > max_chars:
            break
        terms.append(word)
        used += len(word) + 2
    return terms
