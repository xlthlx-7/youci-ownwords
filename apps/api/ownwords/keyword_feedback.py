"""Compare a spoken transcript with the saved wording of one sentence."""

import re
from collections import Counter
from unicodedata import normalize

WORD = re.compile(r"[^\W_]+(?:['’‘][^\W_]+)*")
FUNCTION_WORDS = frozenset({
    'a', 'an', 'the', 'i', 'you', 'he', 'she', 'it', 'we', 'they', 'me', 'him', 'her', 'us', 'them',
    'my', 'your', 'his', 'its', 'our', 'their', 'this', 'that', 'these', 'those', 'am', 'is', 'are', 'was',
    'were', 'be', 'been', 'being', 'do', 'does', 'did', 'have', 'has', 'had', 'as', 'at', 'by', 'for',
    'from', 'in', 'of', 'on', 'to', 'up', 'with', 'and', 'but', 'or', 'so', 'if', 'then', 'than',
    'there', 'here', 'can', 'could', 'will', 'would', 'shall', 'should', 'may', 'might', 'must', 'some',
    'any', 'all', 'very', 'just', 'also',
})
CONTRACTIONS = {"can't": ('can', 'not'), "won't": ('will', 'not'), "shan't": ('shall', 'not')}
SUFFIXES = {"n't": 'not', "'m": 'am', "'re": 'are', "'ve": 'have', "'ll": 'will'}


def word_parts(word):
    value = normalize('NFKC', word).casefold().replace('’', "'").replace('‘', "'")
    if value in CONTRACTIONS:
        return CONTRACTIONS[value]
    for suffix, expansion in SUFFIXES.items():
        if len(value) > len(suffix) and value.endswith(suffix):
            return value[:-len(suffix)], expansion
    return (value,)


def tokens(text):
    return tuple(part for word in WORD.findall(normalize('NFKC', text)) for part in word_parts(word))


def phrase_position(words, phrase):
    if not phrase:
        return -1
    return next((index for index, word in enumerate(words)
                 if word == phrase[0] and words[index:index + len(phrase)] == phrase), -1)


def check_keywords(sentence, answer, target_usages, suggested_keywords):
    original_words = WORD.findall(normalize('NFKC', sentence))
    reference = tokens(sentence)
    spoken = tokens(answer)
    counts = Counter(spoken)
    reference_words = []
    for word in original_words:
        parts = Counter(word_parts(word))
        found = all(counts[part] >= quantity for part, quantity in parts.items())
        reference_words.append({'text': word, 'spoken': found})
        if found:
            counts.subtract(parts)

    candidates = {}
    for usage in target_usages:
        text = usage['quote']
        phrase = tokens(text)
        if phrase_position(reference, phrase) >= 0:
            candidates.setdefault(phrase, (text, set()))[1].add(tokens(usage['word']))
    for text in sorted(suggested_keywords, key=lambda word: -len(tokens(word))):
        phrase = tokens(text)
        if phrase_position(reference, phrase) >= 0 and not any(phrase_position(marked, phrase) >= 0 for marked in candidates):
            candidates[phrase] = (text, set())
    if not candidates:
        content = [word for word in original_words if any(part not in FUNCTION_WORDS for part in word_parts(word))]
        for word in content or original_words:
            candidates.setdefault(word_parts(word), (word, set()))
            if len(candidates) == 4:
                break

    keywords = []
    for phrase in sorted(candidates, key=lambda item: phrase_position(reference, item)):
        text, aliases = candidates[phrase]
        keywords.append({'text': text, 'spoken': any(phrase_position(spoken, variant) >= 0
                                                       for variant in (phrase, *aliases))})
    return keywords, reference_words
