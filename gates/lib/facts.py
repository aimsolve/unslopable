"""The research stage's fact base: records instead of a pile of text.

A fact enters the base only through `FactBase.add`, and everything code can check is checked there:
  - the source is a page that was really saved (`research/sources/`);
  - the quote is in that page's text, word for word (case, spacing, quote marks and dashes aside);
  - the numbers of the value are in the quote; every part of a date (year, month, day) is in the quote.
The answer is a line for the agent, `ok F12` or `rejected: <reason>`, so it can fix the record at once.

Every fact is placed on a topic of the research wiki (`place`): as a general fact, or as an example — a fact about
one place, organization or event — with its place and city, under the general fact of the same topic it illustrates
or, when no source gives a general fact, under the question it illustrates. `wiki` renders the pages from the base,
so the structure is data code checks; the wiki replaces the flat dossier FACTS.md (the author, 04.12: an example of one
venue must never read as general knowledge).

`settle` keeps one value per attribute of an entity: the stronger source wins, equally strong sources that disagree
leave no value; what is dropped stays listed with its reason. `gaps` are what the brief asked for and the research
could not find. The wiki's index lists what was left out and why, the saved pages, and the gaps; no conclusions and
no advice for the plan (the author, 24.11).

Files of a document folder: `research/facts.json` (the base), `research/sources/NN.txt` (saved pages),
`research/wiki/index.md` and `research/wiki/<topic>.md` (the wiki).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
import unicodedata
from contextlib import contextmanager
from datetime import date
from pathlib import Path

ENTITY_KINDS = ("product", "organization", "person", "place", "event", "concept", "other")
FACT_TYPES = ("date", "time", "number", "price", "address", "claim")
SINGLE_VALUED = ("date", "time", "number", "price", "address")  # one value per attribute of an entity
SOURCE_KINDS = ("official", "aggregator", "media", "review")
STRENGTH = {"official": 1, "aggregator": 2, "media": 2, "review": 3}  # the order matters: smaller is stronger
MAX_PAGES = 10          # pages saved per document (the author, 24.11)
PAGE_CHARS = 300_000    # a page longer than this is cut, and `saved` says so
MIN_PAGE_CHARS = 200    # a shorter text is taken for a page drawn by scripts: it goes to WebFetch
BASE = Path("research") / "facts.json"
SOURCES = Path("research") / "sources"
WIKI = Path("research") / "wiki"
WIKI_INDEX = WIKI / "index.md"
ROLES = ("general", "example")
ONE_CASE = ("place", "organization", "event")  # entity kinds that are one case, not general knowledge
PLACEMENT = ("topic", "role", "place", "city", "example_of", "illustrates")
VIA_SCRIPT, VIA_WEBFETCH = "script", "WebFetch"

# Month names, whole words with their inflected forms (English, German, French, Spanish, Italian, Portuguese,
# Polish, Russian, Ukrainian). A name counts only next to a number (a day or a year), as in every written date.
MONTHS = {
    1: "january jan januar jänner janvier janv enero ene gennaio gen janeiro styczeń stycznia январь января січень січня",
    2: "february feb februar février fevrier févr fevr febrero febbraio fevereiro luty lutego февраль февраля лютий "
       "лютого",
    3: "march mar märz maerz mars marzo março marzec marca март марта березень березня",
    4: "april apr avril avr abril abr aprile kwiecień kwietnia апрель апреля квітень квітня",
    5: "may mai mayo maggio mag maio maj maja май мая травень травня",
    6: "june jun juni juin junio giugno giu junho czerwiec czerwca июнь июня червень червня",
    7: "july jul juli juillet juil julio luglio lug julho lipiec lipca июль июля липень липня",
    8: "august aug août aout agosto ago sierpień sierpnia август августа серпень серпня",
    9: "september sep sept septembre septiembre setiembre settembre set setembro wrzesień września сентябрь "
       "сентября вересень вересня",
    10: "october oct oktober okt octobre octubre ottobre ott outubro październik października октябрь октября "
        "жовтень жовтня",
    11: "november nov novembre noviembre novembro listopad listopada ноябрь ноября листопад листопада",
    12: "december dec dezember dez décembre decembre déc diciembre dicembre dic dezembro grudzień grudnia декабрь "
        "декабря грудень грудня",
}
NEAR = 2  # a month name's day or year is at most this many tokens away


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"[‐-―−]", "-", text)                  # dashes and minus
    text = re.sub(r"[‘-‟«»\"'`]", "", text)         # quote marks are not compared
    return re.sub(r"\s+", " ", text).strip()


_NUMBER = re.compile(r"(\d{1,3}(?:[,. ]\d{3})+(?!\d)|\d+[.,](?!0+(?!\d))\d+|\d+)(?:[.,]0+(?!\d))?")


def _number(n: str) -> str:
    if re.fullmatch(r"\d+[.,]\d+", n) and not re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+", n):
        whole, frac = re.split(r"[.,]", n)
        return f"{whole.lstrip('0') or '0'}.{frac.rstrip('0')}"
    return re.sub(r"\D", "", n).lstrip("0") or "0"


def numbers(text: str) -> list[str]:
    """Numbers of a text; a digit group with thousands separators is one number («1,500» = «1500»), a decimal is one
    number («1.5» ≠ «5.1»), and a decimal part of zeros is no number of its own («1.250,00» = «1250»)."""
    return [_number(n) for n in _NUMBER.findall(unicodedata.normalize("NFKC", text or ""))]


def words(text: str) -> list[str]:
    """The words of a value without its numbers: units, currencies, names."""
    return re.findall(r"[^\W\d_]+|[^\w\s.,;:/()-]", norm(text))


def parse_date(value: str) -> list[tuple[int, int | None, int | None]] | None:
    """`YYYY`, `YYYY-MM`, `YYYY-MM-DD`, or a span `A/B` of those with A <= B -> [(year, month, day), ...]."""
    out = []
    for part in [p.strip() for p in value.split("/")]:
        m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", part)
        if not m:
            return None
        y, mo, d = int(m.group(1)), m.group(2) and int(m.group(2)), m.group(3) and int(m.group(3))
        try:
            date(y, mo or 1, d or 1)
        except ValueError:
            return None
        out.append((y, mo, d))
    if len(out) > 2 or (len(out) == 2 and (out[0][0], out[0][1] or 0, out[0][2] or 0) >
                        (out[1][0], out[1][1] or 0, out[1][2] or 0)):
        return None
    return out


_NUMERIC_DATE = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})(?!\d)"
                           r"|(?<!\d)(\d{4})-(\d{2})(?:-(\d{2}))?(?!\d)")


def _numeric_dates(quote: str) -> list[tuple[int, tuple[int, int] | None, int | None]]:
    """(year, (day, month) readings, ...) of the numeric dates of the quote: 5.3.2024 reads as day 5 of March or day 3
    of May; 2024-03-05 and 2024-03 read one way."""
    out = []
    for m in _NUMERIC_DATE.finditer(quote):
        if m.group(4):
            day = int(m.group(6)) if m.group(6) else None
            out.append((int(m.group(4)), int(m.group(5)), day))
        else:
            a, b, y = int(m.group(1)), int(m.group(2)), m.group(3)
            year = int(y) if len(y) == 4 else 2000 + int(y)
            out += [(year, b, a), (year, a, b)]
    return out


def _is_day(token: str, day: int) -> bool:
    return bool(re.fullmatch(rf"0?{day}(?:st|nd|rd|th|er|e|o|º|°)?", token))


def date_in(quote: str, year: int, month: int | None, day: int | None) -> str:
    """'' when every given part of the date is in the quote, else which is not. The year as a number; the month and
    the day together in a numeric date, or the month by its name next to a number and the day a number next to it."""
    q = norm(quote)
    if not re.search(rf"(?<!\d){year}(?!\d)", q):
        return "the year of the date is not in the quote; record only what the page says"
    if month is None:
        return ""
    if any(y == year and mo == month and (day is None or d == day) for y, mo, d in _numeric_dates(q)):
        return ""
    tokens = re.findall(r"\w+", q)
    names = set(MONTHS[month].split())

    def near(i: int) -> range:
        return range(max(0, i - NEAR), min(len(tokens), i + NEAR + 1))

    at = [i for i, t in enumerate(tokens) if t in names and any(re.match(r"\d", tokens[k]) for k in near(i) if k != i)]
    if not at:
        return "the month of the date is not in the quote"
    if day is not None and not any(_is_day(tokens[k], day) for i in at for k in near(i) if k != i):
        return "the day of the date is not in the quote next to its month"
    return ""


def same_value(a: str, b: str) -> bool:
    """One value written two ways: the same numbers, and every word of one starts a word of the other
    («1,250 EUR» = «1250 EUR», «Main St 5» = «Main Street 5», «1500 l» = «1,500 litres»; «35 EUR» ≠ «35 PLN»,
    «8 m» ≠ «8 ft»)."""
    if numbers(a) != numbers(b):
        return False
    wa, wb = words(a), words(b)
    if not numbers(a) and not wa and not wb:
        return norm(a) == norm(b)
    return prefixes_of(wa, wb) or prefixes_of(wb, wa)


def prefixes_of(short: list[str], long_: list[str]) -> bool:
    """Every word of `short` starts a word of `long_`."""
    return all(any(w.startswith(s) for w in long_) for s in short)


def check_fact(f: dict, pages: dict[str, str]) -> str:
    """'' when the fact holds, else why not. `pages`: url -> saved text."""
    entity, ftype = (f.get("entity") or "").strip(), f.get("type")
    value, quote = str(f.get("value") or "").strip(), (f.get("quote") or "").strip()
    url = f.get("source_url") or ""
    if not entity or not value:
        return "entity and value are required"
    if ftype not in FACT_TYPES:
        return f"type must be one of {', '.join(FACT_TYPES)}"
    if f.get("entity_kind") not in ENTITY_KINDS:
        return f"entity_kind must be one of {', '.join(ENTITY_KINDS)}"
    if f.get("source_kind") not in SOURCE_KINDS:
        return f"source_kind must be one of {', '.join(SOURCE_KINDS)}"
    if ftype in SINGLE_VALUED and not (f.get("attribute") or "").strip():
        return f"attribute is required for a {ftype}: say what the value is of"
    if url not in pages:
        return "source url is not a saved page; cite the exact url you were given"
    if not quote:
        return "quote is required: copy the exact words from the page"
    if norm(quote) not in norm(pages[url]):
        return "quote not found verbatim in the saved page"
    if ftype == "date":
        parts = parse_date(value)
        if parts is None:
            return "a date value is YYYY, YYYY-MM, YYYY-MM-DD, or a span A/B of those"
        for y, mo, d in parts:
            why = date_in(quote, y, mo, d)
            if why:
                return why
        return ""
    missing = [n for n in numbers(value) if n not in numbers(quote)]
    if missing:
        return f"numbers {', '.join(missing)} of the value are not in the quote"
    if ftype in ("number", "price", "address"):
        qw = words(quote)
        absent = [w for w in words(value) if not any(q.startswith(w) or w.startswith(q) for q in qw)]
        if absent:
            return f"{', '.join(absent)} of the value not in the quote; write the value in the page's words"
    if ftype == "claim" and len(quote.split()) < 3:
        return "a claim's quote is the page's sentence that states it: three words at least"
    return ""


class BaseUnreadable(Exception):
    """research/facts.json exists but is not a fact base: nothing is written over it."""


class FactBase:
    """The base of one document folder. Every change runs under a lock and is written back atomically, so readers
    adding facts at once never lose each other's facts or share an id."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / BASE
        self.data: dict = {}

    # ---------------------------------------------------------------- storage

    @contextmanager
    def changing(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.parent / ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                self.data = self._read()
                yield self
                fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".tmp-")
                with os.fdopen(fd, "w", encoding="utf-8") as out:
                    json.dump(self.data, out, ensure_ascii=False, indent=1)
                os.replace(tmp, self.path)
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def load(self) -> "FactBase":
        self.data = self._read()
        return self

    def _read(self) -> dict:
        if not self.path.exists():
            data = {}
        else:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise BaseUnreadable(f"{BASE} is not valid JSON ({e}); restore it, nothing was written") from e
            if not isinstance(data, dict):
                raise BaseUnreadable(f"{BASE} is not a fact base (a JSON object); restore it, nothing was written")
        for key, empty in (("next_id", 1), ("sources", {}), ("tried", []), ("facts", []), ("rejected", []),
                           ("dropped", []), ("gaps", []), ("topics", [])):
            data.setdefault(key, empty)
        return data

    @property
    def facts(self) -> list[dict]:
        return self.data["facts"]

    def pages(self) -> dict[str, str]:
        out = {}
        for url, src in self.data["sources"].items():
            try:
                out[url] = (self.folder / src["file"]).read_text(encoding="utf-8")
            except (OSError, KeyError, TypeError):
                pass
        return out

    # ---------------------------------------------------------------- sources

    def may_fetch(self, url: str) -> str:
        """'' when the script may fetch `url` now, else why not. Only saved pages use the budget."""
        if url in self.data["sources"]:
            return "saved already"
        if url in self.data["tried"]:
            return "tried already; read it with WebFetch and pass its text to `save`"
        if len(self.data["sources"]) >= MAX_PAGES:
            return f"page budget used up ({MAX_PAGES} pages saved)"
        self.data["tried"].append(url)
        return ""

    def may_save(self, url: str) -> str:
        if url in self.data["sources"]:
            return "saved already"
        if len(self.data["sources"]) >= MAX_PAGES:
            return f"page budget used up ({MAX_PAGES} pages saved)"
        return ""

    def save_page(self, url: str, text: str, via: str) -> str:
        rel = str(SOURCES / f"{len(self.data['sources']) + 1:02d}.txt")
        page = text[:PAGE_CHARS]
        (self.folder / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.folder / rel).write_text(page, encoding="utf-8")
        self.data["sources"][url] = {"file": rel, "via": via, "saved": date.today().isoformat()}
        cut = f", cut at {PAGE_CHARS} of {len(text)} chars" if len(text) > PAGE_CHARS else ""
        return f"saved {url} -> {rel} ({len(page)} chars{cut})"

    # ---------------------------------------------------------------- facts

    def add(self, f: dict, url: str) -> str:
        f = {**f, "source_url": url}
        why = check_fact(f, self.pages())
        if not why:
            for g in self.facts:
                if (g.get("entity") == f["entity"].strip() and norm(g.get("attribute") or "") == norm(f.get("attribute") or "")
                        and g.get("source_url") == url and numbers(str(g.get("value"))) == numbers(str(f["value"]))
                        and words(str(g.get("value"))) == words(str(f["value"]))):
                    why = f"already in the base as {g['id']}"
                    break
        if why:
            self.data["rejected"].append({"entity": f.get("entity", ""), "value": str(f.get("value", "")),
                                          "source_url": url, "reason": why})
            return f"rejected: {why}"
        fid = f"F{self.data['next_id']}"
        self.data["next_id"] += 1
        self.facts.append({"id": fid, "entity": f["entity"].strip(), "entity_kind": f["entity_kind"],
                           "type": f["type"], "attribute": (f.get("attribute") or "").strip(),
                           "value": str(f["value"]).strip(), "quote": f["quote"].strip(), "source_url": url,
                           "source_kind": f["source_kind"]})
        return f"ok {fid}"

    def by_entity(self) -> dict[str, list[dict]]:
        out: dict[str, list[dict]] = {}
        for f in self.facts:
            out.setdefault(f.get("entity"), []).append(f)
        return out

    def failing(self) -> list[tuple[dict, str]]:
        """The facts of the base that do not hold (written some other way than `add`), with why."""
        pages, seen, out = self.pages(), set(), []
        for f in self.facts:
            if not isinstance(f, dict):
                out.append(({}, "not a record"))
                continue
            fid = f.get("id")
            why = check_fact(f, pages)
            if not why and not (isinstance(fid, str) and re.fullmatch(r"F\d+", fid)):
                why = "no fact number (`id` F<n>)"
            elif not why and fid in seen:
                why = f"{fid} is the number of another fact too"
            seen.add(fid)
            if why:
                out.append((f, why))
        return out

    def remove(self, fid: str, reason: str) -> str:
        """Take a fact out of the base (one that does not hold, or was added by mistake); it is kept as rejected."""
        for f in self.facts:
            if isinstance(f, dict) and f.get("id") == fid:
                self.facts.remove(f)
                self.data["rejected"].append({"entity": f.get("entity", ""), "value": str(f.get("value", "")),
                                              "source_url": f.get("source_url", ""), "reason": f"removed: {reason}"})
                return f"ok: {fid} removed"
        return f"no fact {fid} in the base"

    def entity_lines(self) -> list[str]:
        out = []
        for name, fs in self.by_entity().items():
            attrs = list(dict.fromkeys(f.get("attribute") for f in fs if f.get("attribute")))
            out.append(name + (f" — attributes: {'; '.join(attrs)}" if attrs else ""))
        return out

    def duplicates(self) -> list[str]:
        """Entities that may be one thing (one name inside the other) and attributes of one entity that may be one
        attribute (every word of one starts a word of the other). The lead agent decides; code only points."""
        def key(name: str) -> str:
            return re.sub(r"\s+", " ", re.sub(r"[^\w ]", " ", norm(name).split("(")[0])).strip()

        groups = self.by_entity()
        names, out = list(groups), []
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                ka, kb = key(a), key(b)
                if groups[a][0]["entity_kind"] == groups[b][0]["entity_kind"] and ka and kb and (ka in kb or kb in ka):
                    out.append(f"- entities {a!r} <-> {b!r} (one name contains the other)")
        for name, fs in groups.items():
            attrs = list(dict.fromkeys((f.get("type"), f.get("attribute")) for f in fs if f.get("attribute")))
            for i, (ta, a) in enumerate(attrs):
                for tb, b in attrs[i + 1:]:
                    wa, wb = re.findall(r"\w+", norm(a)), re.findall(r"\w+", norm(b))
                    if ta == tb and norm(a) != norm(b) and wa and wb and (prefixes_of(wa, wb) or prefixes_of(wb, wa)):
                        out.append(f"- attributes of {name!r}: {a!r} <-> {b!r} (one may be the other)")
        return out

    def merge(self, canonical: str, aliases: list[str]) -> str:
        names = set(self.by_entity())
        missing = [a for a in [canonical, *aliases] if a not in names]
        if missing:
            return f"unknown entities: {', '.join(missing)}"
        for f in self.facts:
            if f["entity"] in aliases:
                f["entity"] = canonical
        return f"ok: {len(aliases)} merged into {canonical!r}"

    def merge_attribute(self, entity: str, canonical: str, aliases: list[str]) -> str:
        fs = self.by_entity().get(entity)
        if not fs:
            return f"unknown entity: {entity}"
        have = {f.get("attribute") for f in fs}
        missing = [a for a in [canonical, *aliases] if a not in have]
        if missing:
            return f"unknown attributes of {entity!r}: {', '.join(missing)}"
        for f in fs:
            if f.get("attribute") in aliases:
                f["attribute"] = canonical
        return f"ok: {len(aliases)} attributes of {entity!r} merged into {canonical!r}"

    # ---------------------------------------------------------------- topics and placement

    def topic_slugs(self) -> dict[str, str]:
        return {t["slug"]: t["title"] for t in self.data["topics"]}

    def seed_topics(self) -> None:
        """One topic per numbered goal of BRIEF.md, when the base has none yet."""
        if self.data["topics"]:
            return
        for title in brief_goals(self.folder):
            self.add_topic(title)

    def add_topic(self, title: str) -> str:
        title = " ".join((title or "").split())
        if not title:
            return "rejected: a topic needs a title"
        slug = slugify(title)
        if slug == "index":  # the wiki's own index page
            slug = "index-topic"
        same = next((t for t in self.data["topics"] if t["slug"] == slug), None)
        if same and _fold(same["title"]) == _fold(title):
            return f"exists {slug}"
        n = 2
        while slug in self.topic_slugs():
            slug = f"{slugify(title) if slugify(title) != 'index' else 'index-topic'}-{n}"
            n += 1
        self.data["topics"].append({"slug": slug, "title": title})
        return f"ok {slug}"

    def topic_lines(self) -> list[str]:
        counts: dict[str, int] = {}
        for f in self.facts:
            counts[f.get("topic")] = counts.get(f.get("topic"), 0) + 1
        return [f"- {t['slug']}: {t['title']} ({counts.get(t['slug'], 0)} facts)" for t in self.data["topics"]]

    def pending(self) -> list[dict]:
        return [f for f in self.facts if not f.get("topic")]

    def place(self, item: dict) -> str:
        """Place one fact on a topic; the answer line names the fact."""
        fid = str(item.get("id") or "")
        f = next((g for g in self.facts if g.get("id") == fid), None)
        if f is None:
            return f"rejected {fid or '?'}: no such fact in the base"
        new = {k: (" ".join(str(item[k]).split()) if item.get(k) not in (None, "") else None) for k in PLACEMENT}
        why = self._placement_error(f, new, self.pages(), pending_general=None)
        pointed = [g["id"] for g in self.facts if g.get("example_of") == fid and g is not f]
        if not why and pointed and (new["role"] == "example" or new["topic"] != f.get("topic")):
            why = f"{', '.join(pointed)} are examples of {fid}; place those first"
        if why:
            return f"rejected {fid}: {why}"
        for k in PLACEMENT:
            if new[k] is None:
                f.pop(k, None)
            else:
                f[k] = new[k]
        return f"ok {fid}"

    def _placement_error(self, f: dict, p: dict, pages: dict[str, str], pending_general) -> str:
        """'' when the placement `p` of fact `f` holds, else why not."""
        if p.get("topic") not in self.topic_slugs():
            return (f"unknown topic {p.get('topic')!r}; run `topics` for the slugs, or add one with `topic`")
        if p.get("role") not in ROLES:
            return "role must be general or example"
        if p["role"] == "general":
            extra = [k for k in ("place", "example_of", "illustrates") if p.get(k)]
            if extra:
                return f"a general fact carries no {', '.join(extra)}"
            if f.get("entity_kind") not in ONE_CASE:
                return "a general fact carries no city" if p.get("city") else ""
            if self._brief_names(f.get("entity", "")):
                return ""
            city = p.get("city")
            if city and city_on_page(city, pages.get(f.get("source_url"), "")) and self._brief_names(city):
                return ""
            return (f"a fact about one {f.get('entity_kind')} is an example, unless the brief is about it: place it "
                    f"as an example, or give as city the city the brief names, as the fact's page says it")
        if not p.get("place"):
            return "an example needs its place (whose fact it is)"
        if bool(p.get("example_of")) == bool(p.get("illustrates")):
            return ("an example needs exactly one of example_of (the general fact it illustrates) or illustrates "
                    "(the question it illustrates, when no source gives a general fact)")
        if p.get("city") and not any(city_on_page(p["city"], pages.get(u, "")) for u in self._place_urls(f, p)):
            return (f"the city {p['city']!r} is not on a source page of {p['place']!r}; take it from a page, or "
                    f"leave the city out when no page gives it")
        if p.get("example_of"):
            g = next((x for x in self.facts if x.get("id") == p["example_of"]), None)
            if g is None or g.get("role") != "general" or g.get("topic") != p["topic"] or g is f:
                return f"example_of {p['example_of']} is not a general fact of the topic {p['topic']!r}"
        return ""

    def _brief_names(self, name: str) -> bool:
        """BRIEF.md names `name` (every word, an inflected form counts)."""
        try:
            brief = (self.folder / "BRIEF.md").read_text(encoding="utf-8")
        except OSError:
            return False
        return name_on_page(name, brief, proper=True)

    def _place_urls(self, f: dict, p: dict) -> list[str]:
        """The pages a city of the place may come from: the fact's own and those of the facts already placed as
        examples of the same place."""
        urls = [f.get("source_url")]
        urls += [g.get("source_url") for g in self.facts if g.get("place") == p.get("place") and g is not f]
        return list(dict.fromkeys(u for u in urls if u))

    def placement_errors(self) -> list[tuple[dict, str]]:
        """The placed facts whose placement does not hold (a base edited by hand)."""
        pages = self.pages()
        out = []
        for f in self.facts:
            if f.get("topic") or f.get("role"):
                why = self._placement_error(f, {k: f.get(k) for k in PLACEMENT}, pages, None)
                if why:
                    out.append((f, why))
        return out

    def orphan_examples(self) -> int:
        """Examples whose general fact left the base (dropped in a conflict, removed) go under «Examples only»."""
        kept = {f.get("id") for f in self.facts}
        n = 0
        for f in self.facts:
            if f.get("role") == "example" and f.get("example_of") and f["example_of"] not in kept:
                gone = next((d for d in self.data["dropped"] if d.get("id") == f["example_of"]), None)
                f["illustrates"] = (f"{gone.get('entity')} · {gone.get('attribute') or gone.get('type')}" if gone
                                    else f"the fact {f['example_of']}, no longer in the base")
                f.pop("example_of")
                n += 1
        return n

    # ---------------------------------------------------------------- gaps

    def add_gap(self, text: str) -> str:
        """Something the brief asked for that the research could not find, so the planner builds no section on it."""
        text = " ".join((text or "").split())
        if not text:
            return "rejected: the gap is empty; say what the brief asked for and was not found"
        if text not in self.data["gaps"]:
            self.data["gaps"].append(text)
        return "ok"

    # ---------------------------------------------------------------- conflicts

    @staticmethod
    def _key(f: dict) -> tuple:
        return (f.get("entity"), f.get("type"), norm(f.get("attribute") or ""))

    @staticmethod
    def _agree(fs: list[dict]) -> bool:
        """Every two values of these facts are the same value («35» agrees with «35 EUR» and with «35 PLN», but
        those two do not agree, so the three do not)."""
        return all(same_value(str(a.get("value")), str(b.get("value"))) for i, a in enumerate(fs) for b in fs[i + 1:])

    def conflicts(self) -> list[list[dict]]:
        """Groups of facts of one entity and one single-valued attribute whose values are not all the same."""
        groups: dict[tuple, list[dict]] = {}
        for f in self.facts:
            if f.get("type") in SINGLE_VALUED:
                groups.setdefault(self._key(f), []).append(f)
        return [fs for fs in groups.values() if not self._agree(fs)]

    def settle(self) -> int:
        """One value per attribute of an entity: the strongest source's stays; when the strongest sources disagree,
        the whole group goes. The facts dropped before take part, so a value added after a dispute does not stand
        alone. Dropped facts leave the base and are kept in `dropped` with the reason."""
        n = 0
        dropped: dict[tuple, list[dict]] = {}
        for f in self.data["dropped"]:
            dropped.setdefault(self._key(f), []).append(f)
        groups: dict[tuple, list[dict]] = {}
        for f in self.facts:
            if f.get("type") in SINGLE_VALUED:
                groups.setdefault(self._key(f), []).append(f)
        for key, same in groups.items():
            every = same + dropped.get(key, [])
            if self._agree(every):
                continue
            tiers: dict[int, list[dict]] = {}
            for f in every:
                tiers.setdefault(STRENGTH.get(f.get("source_kind"), 9), []).append(f)
            order = sorted(tiers)
            top = tiers[order[0]]
            # the strongest tier wins when it agrees; each weaker tier keeps the facts that agree with every fact
            # kept so far, and only while they also agree among themselves («35» kept, then «35 EUR» and «35 PLN»
            # of one weaker tier disagree, so both go)
            kept = list(top) if self._agree(top) else []
            if kept:
                for strength in order[1:]:
                    cand = [f for f in tiers[strength]
                            if all(same_value(str(k.get("value")), str(f.get("value"))) for k in kept)]
                    if cand and self._agree(kept + cand):
                        kept += cand
            for f in same:
                if any(f is k for k in kept):
                    continue
                self.facts.remove(f)
                self.data["dropped"].append({**f, "reason": "conflict: weaker source" if kept
                                             else "disputed: equal sources disagree"})
                n += 1
        return n

    # ---------------------------------------------------------------- output

    def compact(self) -> str:
        lines = []
        for name, fs in self.by_entity().items():
            lines.append(f"{name} ({fs[0].get('entity_kind')})")
            lines += [f"  {f.get('id')} {_what(f)}: {f.get('value')} [{f.get('source_kind')}]{_placed(f)}" for f in fs]
        return "\n".join(lines) or "(empty)"

    def wiki(self) -> dict[str, str]:
        """The research wiki: `index.md` and one page per topic that holds facts, rendered from the base."""
        topics = [t for t in self.data["topics"] if any(f.get("topic") == t["slug"] for f in self.facts)]
        pages: dict[str, str] = {}
        rows = []
        for t in topics:
            fs = [f for f in self.facts if f.get("topic") == t["slug"]]
            general = [f for f in fs if f.get("role") == "general"]
            examples = [f for f in fs if f.get("role") == "example"]
            out = [f"# {t['title']}", "",
                   "Facts of the research on this topic. A line marked «example» is a fact about one place, "
                   "organization or event: use it only as an example the text announces as one, naming the place "
                   "and the city.", ""]
            if general:
                out += ["## General", ""]
                for name, group in _by_entity(general).items():
                    out.append(f"### {name} ({group[0].get('entity_kind')})")
                    for f in sorted(group, key=lambda x: (STRENGTH.get(x.get("source_kind"), 9), _num_id(x))):
                        out.append(_line(f))
                        out += ["  " + _line(e) for e in sorted(examples, key=_num_id) if e.get("example_of") == f.get("id")]
                    out.append("")
            alone = [e for e in examples if e.get("illustrates")]
            if alone:
                out += ["## Examples only", "",
                        "No source gives a general fact for these questions; each has examples only.", ""]
                for q in dict.fromkeys(e["illustrates"] for e in alone):
                    out.append(f"### {q}")
                    out += [_line(e) for e in sorted(alone, key=_num_id) if e["illustrates"] == q]
                    out.append("")
            pages[f"{t['slug']}.md"] = "\n".join(out).rstrip() + "\n"
            rows.append(f"- [{t['title']}]({t['slug']}.md) — {len(fs)} facts, {len(examples)} examples")
        idx = ["# Research wiki", "",
               "Built by code from the research's fact base `research/facts.json` (each fact with its verbatim quote; "
               "the saved pages are in `research/sources/`). One page per topic; a fact stands on one page only. A "
               "fact about one place, organization or event is an example: it stands under the general fact it "
               "illustrates, or under «Examples only» when no source gives a general fact.", ""]
        if rows:
            idx += ["## Topics", "", *rows, ""]
        if self.data["dropped"]:
            idx += ["## Left out", ""]
            for f in self.data["dropped"]:
                idx.append(f"- {f.get('id')} {f.get('entity')} · {f.get('attribute') or f.get('type')}: "
                           f"{f.get('value')} — {f.get('source_kind')}: {f.get('source_url')} — {f.get('reason')}")
            idx.append("")
        if self.data["sources"]:
            idx += ["## Sources", ""]
            for url, src in self.data["sources"].items():
                via = (" — read through WebFetch: the text a model returned, not the page itself"
                       if src.get("via") == VIA_WEBFETCH else "")
                idx.append(f"- {url} — `{src['file']}`, saved {src.get('saved', '')}{via}")
            idx.append("")
        alone_lines = []
        for t in topics:
            alone = [f for f in self.facts if f.get("topic") == t["slug"] and f.get("illustrates")]
            for q in dict.fromkeys(e["illustrates"] for e in alone):
                where = ", ".join(dict.fromkeys(f"{e['place']} ({e['city']})" if e.get("city") else e["place"]
                                                for e in alone if e["illustrates"] == q))
                alone_lines.append(f"- {t['title']} — {q}: no general fact found, only an example: {where}")
        no_city = list(dict.fromkeys(f["place"] for f in self.facts if f.get("role") == "example" and not f.get("city")))
        if no_city:
            alone_lines.append(f"- the city of these examples, no source page gives it: {'; '.join(no_city)}")
        if self.data["gaps"] or alone_lines:
            idx += ["## Not found", "", *[f"- {g}" for g in self.data["gaps"]], *alone_lines, ""]
        pages["index.md"] = "\n".join(idx).rstrip() + "\n"
        return pages

    def write_wiki(self) -> dict[str, str]:
        wiki = self.folder / WIKI
        wiki.mkdir(parents=True, exist_ok=True)
        pages = self.wiki()
        for old in wiki.glob("*.md"):
            if old.name not in pages:
                old.unlink()
        for name, text in pages.items():
            (wiki / name).write_text(text, encoding="utf-8")
        return pages


def _what(f: dict) -> str:
    return f"{f.get('type')} {f['attribute']}" if f.get("attribute") else str(f.get("type"))


def _placed(f: dict) -> str:
    """Where a fact stands in the wiki, for `list`: « · <topic> general», « · <topic> example: <place>, <city> → F12»."""
    if not f.get("topic"):
        return " · not placed"
    if f.get("role") != "example":
        return f" · {f['topic']} general"
    where = f"{f.get('place')}, {f.get('city') or 'no city'}"
    to = f"→ {f['example_of']}" if f.get("example_of") else f"illustrates: {f.get('illustrates')}"
    return f" · {f['topic']} example: {where} {to}"


def _num_id(f: dict) -> int:
    m = re.fullmatch(r"F(\d+)", str(f.get("id")))
    return int(m.group(1)) if m else 10 ** 9


def _line(f: dict) -> str:
    quote = f" «{f.get('quote')}»" if f.get("type") == "claim" else ""
    ex = (f" · example: {f.get('place')}, {f.get('city') or 'city not stated by the sources'}"
          if f.get("role") == "example" else "")
    return (f"- {f.get('id')} {f.get('attribute') or f.get('type')}: {f.get('value')}{quote}{ex} — "
            f"{f.get('source_kind')}: {f.get('source_url')}")


def _by_entity(fs: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f in fs:
        out.setdefault(f.get("entity"), []).append(f)
    return out


def _fold(t: str) -> str:
    """Lower case without diacritics, any script kept («Kraków» → «krakow», «Йога» → «иога»)."""
    t = unicodedata.normalize("NFKD", (t or "").replace("ł", "l").replace("Ł", "L"))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def slugify(title: str) -> str:
    return "-".join(re.findall(r"\w+", _fold(title).replace("_", " "))[:8]) or "topic"


def name_on_page(name: str, page: str, proper: bool = False) -> bool:
    """The words of `name` stand on the page side by side, in order, each matched by its first max(4, len-2) letters
    followed by an ending of at most 4 letters, so an inflected form counts («Kraków» — «w Krakowie», «Nowy Sącz» —
    «w Nowym Sączu») and a longer word does not («Krakowska»). With `proper`, a word written with a capital in `name`
    keeps its capital on the page, so a name made of common words («Pottery Studio») is not found in «a pottery studio»."""
    words_ = re.findall(r"\w+", name or "")
    if not words_:
        return False
    parts = []
    for w in words_:
        f = _fold(w)
        stem = f[:max(4, len(f) - 2)] if len(f) > 4 else f
        cap = proper and w[:1].isupper()
        first = f"(?-i:{re.escape(stem[0].upper())})" if cap else re.escape(stem[0])
        parts.append(first + re.escape(stem[1:]) + r"\w{0,4}")
    text = "".join(c for c in unicodedata.normalize("NFKD", (page or "").replace("ł", "l").replace("Ł", "L"))
                   if not unicodedata.combining(c))
    return re.search(r"(?<!\w)" + r"\W+".join(parts) + r"(?!\w)", text, re.I) is not None


def city_on_page(city: str, page: str) -> bool:
    """The city is on the page (`name_on_page`)."""
    return name_on_page(city, page)


def brief_goals(folder: Path) -> list[str]:
    """The numbered items under `## Goals` of BRIEF.md, each cut at its first colon."""
    p = Path(folder) / "BRIEF.md"
    if not p.is_file():
        return []
    out, inside = [], False
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower().startswith("goal")
            continue
        m = re.match(r"\s*\d+[.)]\s+(.+)", line) if inside else None
        if m:
            out.append(m.group(1).split(":")[0].strip().rstrip("."))
    return out
