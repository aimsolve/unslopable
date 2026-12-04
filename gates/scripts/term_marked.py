"""term-marked (script): an explain term is in italics or bold at its first use; in italics only under GATES.md
`bold: none`, where the text has no emphasis bold."""
from __future__ import annotations

import re

from docs import Doc
from common import Failure, _cut, first_uses, term_pattern, where
from bold_emphasis import bold_mode, required_spans


_EMPH_SPAN = re.compile(r"(\*\*|__)(?=\S).+?(?<=\S)\1|(?<![*\w])\*(?=[^\s*]).+?(?<=[^\s*])\*(?![*\w])|"
                        r"(?<![_\w])_(?=[^\s_]).+?(?<=[^\s_])_(?![_\w])")


_ITALIC_SPAN = re.compile(r"(?<![*\w])\*(?=[^\s*]).+?(?<=[^\s*])\*(?![*\w])|"
                          r"(?<![_\w])_(?=[^\s_]).+?(?<=[^\s_])_(?![_\w])")


def _in_italics(raw: str, a: int, b: int) -> bool:
    """raw[a:b] is in italics: wrapped in one `*` or `_` (or `***`, bold italics), or inside a longer italic phrase."""
    before, after = raw[:a], raw[b:]
    for c in "*_":
        if re.search(rf"(?:^|[^{c}]){re.escape(c)}$|{re.escape(c * 3)}$", before) and \
                re.match(rf"{re.escape(c)}(?!{re.escape(c)})|{re.escape(c * 3)}", after):
            return True
    return any(x <= a and b <= y for x, y in (e.span() for e in _ITALIC_SPAN.finditer(raw)))


def gate_term_marked(doc: Doc) -> list[Failure]:
    """An `explain` term is in italics or bold at its first use in the document; under `bold: none` in italics."""
    out = []
    italics_only = bold_mode(doc) == "none"
    for term, u in first_uses(doc).items():
        raw = doc.text.blocks[u.block].text  # unit texts are plain; the markup is in the block's raw text
        m = term_pattern(term).search(raw)
        if m is None:
            continue  # the markup splits the term; the plain text found it, so it is marked in some way
        if italics_only:
            b = doc.text.blocks[u.block]
            if _in_italics(raw, m.start(), m.end()) or \
                    any(a <= m.start() and m.end() <= z for a, z in required_spans(b)):
                continue  # in italics, or in the bold a form requires (a definition's term, a tile's title)
            out.append(Failure("term-marked", where(u, doc.text.blocks), _cut(u.text),
                               f"the first use of «{term}» (an `explain` term) is not in italics: write it "
                               f"*{m.group(0)}* here (GATES.md says `bold: none`, so not in bold)"))
            continue
        before, after = raw[:m.start()], raw[m.end():]
        if re.search(r"(\*{1,2}|_{1,2})$", before) and re.match(r"(\*{1,2}|_{1,2})", after):
            continue
        if any(a <= m.start() and m.end() <= b for a, b in (e.span() for e in _EMPH_SPAN.finditer(raw))):
            continue  # inside a longer bold or italic phrase («**the pump holds the water**»)
        out.append(Failure("term-marked", where(u, doc.text.blocks), _cut(u.text),
                           f"the first use of «{term}» (an `explain` term) is not marked: write it in italics "
                           f"(*{m.group(0)}*) or bold here"))
    return out
