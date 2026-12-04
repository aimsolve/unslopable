"""Paragraph cohesion, the parse for English. Runs under uv with spaCy (see common.UV_SPACY).

stdin: a JSON list of paragraphs, each a list of sentences. stdout: a JSON list, one entry per paragraph:
  {"subjects": [{"text": "the open risks", "head": "risk", "pron": false, "linked": true}, ...],
   "lists": [{"s": 2, "items": ["web search", "memory", "the transcripts"]}, ...],
   "things": [{"text": "group access", "s": 0}, {"text": "«No one yet»", "s": 5}, ...], "words": 89}

subjects: the subject of each sentence's main clause, as its noun phrase. `linked` says whether the sentence's
subject is a pronoun, a word of the sentence before (its head's lemma) or the subject the paragraph is on (the last
subject that was not a pronoun); the first sentence is linked.
lists: every coordination of three or more items in one sentence («A, B and C»), as the parse finds it.
things: every distinct thing the paragraph names, in order of first appearance, with the sentence it first appears
in: the head of a noun or a proper noun with its compound words («group access», «R&D repository»), a quoted label
(«No one yet») as one thing, words too general to be a thing («way», «time», «part») left out. Things are told
apart by the lemma of their head, so «plugin» and «plugins» are one, and so are «the staging server» and «the
server» after it (the text is the first form). words: the paragraph's word count.
All are marks for the judges (gate-fact-soup, gate-inline-list, gate-overloaded-paragraph); the script fails
nothing by itself.
"""
import json
import re
import sys

import spacy

SUBJ = {"nsubj", "nsubjpass", "csubj", "csubjpass", "expl"}
PRON = {"it", "they", "this", "these", "that", "those", "he", "she", "we", "its", "their", "which"}
# nouns that name no thing of their own a reader has to hold
GENERIC = {"way", "thing", "time", "part", "kind", "case", "one", "lot", "number", "example", "fact", "point", "place",
           "end", "sort", "type", "use", "need", "today", "moment"}
QUOTED = re.compile(r"«[^»]+»|“[^”]+”|\"[^\"]+\"")
WORD = re.compile(r"[^\W_][\w'’&.-]*")


def _short(toks, n=8):
    words = [t.text for t in toks if not t.is_space]
    return " ".join(words[:n]) + (" …" if len(words) > n else "")


def subject(sent, chunks):
    root = sent.root
    cand = [c for c in root.children if c.dep_ in SUBJ]
    if not cand:  # «X is Y because …» parsed with the copula elsewhere: take the first subject in the sentence
        cand = [t for t in sent if t.dep_ in SUBJ]
    if not cand:
        return None
    s = cand[0]
    span = next((c for c in chunks if c.start <= s.i < c.end), None)
    text = span.text if span is not None else _short(s.subtree)
    return {"text": text, "head": s.lemma_.lower(), "pron": s.lower_ in PRON or s.pos_ == "PRON"}


def coordinations(sent):
    """Items of every coordination with three or more members."""
    out = []
    for t in sent:
        if t.dep_ == "conj":
            continue
        items, todo = [t], [t]
        while todo:
            x = todo.pop()
            for c in x.children:
                if c.dep_ == "conj":
                    items.append(c)
                    todo.append(c)
        if len(items) < 3:
            continue
        items.sort(key=lambda x: x.i)
        texts = []
        for it in items:
            skip = set()
            for c in it.children:
                if c.dep_ in ("conj", "cc", "punct", "preconj"):
                    skip |= {y.i for y in c.subtree}
            texts.append(_short([y for y in it.subtree if y.i not in skip], 6))
        out.append(texts)
    return out


def things_of(doc, s, i, seen):
    """Adds the things sentence `s` (parsed as `doc`, index i) names first to `seen` {key: {"text", "s"}}."""
    quotes = [(m.start(), m.end()) for m in QUOTED.finditer(s)]
    inside = lambda t: any(a <= t.idx < b for a, b in quotes)  # noqa: E731
    found = [(a, s[a + 1:b - 1].strip().lower(), s[a:b]) for a, b in quotes]
    for t in doc:
        if t.pos_ not in ("NOUN", "PROPN") or t.dep_ == "compound" or inside(t):
            continue
        lemma = t.lemma_.lower()
        if lemma in GENERIC or not any(c.isalpha() for c in lemma):
            continue
        comp = [c for c in t.children if c.dep_ == "compound" and not inside(c)]
        start = min([t.idx] + [c.idx for c in comp])
        # keyed on the head alone: «the staging server», then «the server», is one thing the reader already holds
        found.append((start, lemma, s[start:t.idx + len(t.text)]))
    for _, key, text in sorted(found):
        seen.setdefault(key, {"text": text, "s": i})


def analyse(nlp, sentences):
    subjects, lists, seen = [], [], {}
    prev_lemmas, topic = set(), ""
    for i, s in enumerate(sentences):
        doc = nlp(s)
        things_of(doc, s, i, seen)
        chunks = list(doc.noun_chunks)
        subj = None
        for sent in doc.sents:
            subj = subject(sent, chunks)
            if subj:
                break
        if subj is None:
            subj = {"text": "", "head": "", "pron": False}
        subj["linked"] = bool(i == 0 or subj["pron"] or (subj["head"] and (subj["head"] in prev_lemmas
                                                                         or subj["head"] == topic)))
        if subj["head"] and not subj["pron"]:
            topic = subj["head"]
        subjects.append(subj)
        for items in coordinations(doc):
            lists.append({"s": i, "items": items})
        prev_lemmas = {t.lemma_.lower() for t in doc if t.is_alpha and not t.is_stop}
    return {"subjects": subjects, "lists": lists, "things": list(seen.values()),
            "words": sum(len(WORD.findall(s)) for s in sentences)}


def main():
    paragraphs = json.load(sys.stdin)
    nlp = spacy.load("en_core_web_sm", exclude=["ner"])
    print(json.dumps([analyse(nlp, p) for p in paragraphs], ensure_ascii=False))


if __name__ == "__main__":
    main()
