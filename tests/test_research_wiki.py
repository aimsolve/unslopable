"""Tests of the research wiki: every checked fact is placed on a topic page of `research/wiki/` instead of the flat
dossier FACTS.md, a one-venue fact stands as an example (with its place and city) under the general fact it
illustrates or under «Examples only», and three gates guard it: wiki-placed, case-anchored, plan-case-marked.

The contract (R = skills/research/research.py):
  R topics <folder>             seeds one topic per numbered item under `## Goals` of BRIEF.md on the first call;
                                prints `- <slug>: <title> (<n> facts)`
  R topic <folder> "<title>"    `ok <slug>` / `exists <slug>`
  R pending <folder>            one line per unplaced fact starting with its id, or `none`
  R place <folder>  < json      `ok F12` / `rejected F12: <reason>`, one per item
  R finish <folder>             refuses while a fact is unplaced; writes research/wiki/index.md and <slug>.md

Where a test edits the base by hand it changes, in any JSON file under research/ (not the saved pages), only the
values of the JSON objects that hold the example's city, so it does not depend on the layout of the placements.

  python3 -m pytest tests/test_research_wiki.py -q
"""
from __future__ import annotations

try:
    from tests.test_research import LIBRARY, ROOT, DocCase, FILLER, cli, section, _gate_paths
except ImportError:  # run from inside tests/
    from test_research import LIBRARY, ROOT, DocCase, FILLER, cli, section, _gate_paths

import json
import re
import unittest
from pathlib import Path

# ---------------------------------------------------------------- pages (no test reaches the internet: `save` only)

PRICES_URL = "https://halls.example/price-list"
PRICES_TEXT = ("In Polish cities an hour of a school sports hall costs from 80 to 150 zł. "
               "Halls are booked by clubs and schools. A booking is made a week ahead." + FILLER)
WIERZBA_URL = "https://wierzba.example/hall"
WIERZBA_TEXT = ("Ośrodek Wierzba w Krakowie rents its hall for 120 zł per hour. "
               "A club from Nowy Targ books it on Sundays." + FILLER)
SACZ_URL = "https://mosir.example/hala"
SACZ_TEXT = ("Hala MOSiR w Nowym Sączu costs 90 zł per hour on weekdays. "
             "It is open from 7 to 22 every day." + FILLER)
FORUM_URL = "https://forum.example/halls"
FORUM_TEXT = ("On our forum people say an hour of a school sports hall costs about 100 zł in most towns." + FILLER)

BRIEF = """# Brief

A guide for a club that wants to rent a sports hall.

## Goals

1. Hall prices
2. Who books a hall
3. What to bring

## Out of scope

- Outdoor pitches
"""

PRICE_TOPIC = "hall-prices"
WHO_TOPIC = "who-books-a-hall"
BRING_TOPIC = "what-to-bring"
ROOM_COST = "How much an hour of a room costs"


def fact(entity, attribute, value, quote, kind="number", entity_kind="product", source_kind="official") -> dict:
    return {"entity": entity, "entity_kind": entity_kind, "type": kind, "attribute": attribute, "value": value,
            "quote": quote, "source_kind": source_kind}


def general(fid, topic=PRICE_TOPIC) -> dict:
    return {"id": fid, "topic": topic, "role": "general"}


def example(fid, place, city, topic=PRICE_TOPIC, example_of=None, illustrates=None) -> dict:
    item = {"id": fid, "topic": topic, "role": "example", "place": place, "city": city}
    if example_of is not None:
        item["example_of"] = example_of
    if illustrates is not None:
        item["illustrates"] = illustrates
    return item


def edit_city_objects(obj, city: str, change):
    """`change(dict) -> dict` applied to every JSON object that holds `city` as one of its own values; (obj, n)."""
    if isinstance(obj, list):
        out, n = [], 0
        for x in obj:
            y, k = edit_city_objects(x, city, change)
            out.append(y)
            n += k
        return out, n
    if isinstance(obj, dict):
        out, n = {}, 0
        for key, x in obj.items():
            y, k = edit_city_objects(x, city, change)
            out[key] = y
            n += k
        if city in out.values():
            return change(out), n + 1
        return out, n
    return obj, 0


class WikiCase(DocCase):
    """A folder with goals in BRIEF.md, four saved pages and four facts:
    F1 general price (80 zł), F2 who books (claim), F3 Wierzba in Kraków (120 zł), F4 MOSiR in Nowy Sącz (90 zł)."""

    def setUp(self):
        super().setUp()
        (self.folder / "BRIEF.md").write_text(BRIEF, encoding="utf-8")
        for url, text in ((PRICES_URL, PRICES_TEXT), (WIERZBA_URL, WIERZBA_TEXT), (SACZ_URL, SACZ_TEXT),
                          (FORUM_URL, FORUM_TEXT)):
            self.save(url, text)
        self.f1 = self.add_ok(PRICES_URL, fact("Sports hall rental", "price per hour", "80 zł",
                                               "an hour of a school sports hall costs from 80 to 150 zł"))
        self.f2 = self.add_ok(PRICES_URL, fact("Sports hall rental", "who books", "clubs and schools",
                                               "Halls are booked by clubs and schools", kind="claim"))
        self.f3 = self.add_ok(WIERZBA_URL, fact("Ośrodek Wierzba", "price per hour", "120 zł",
                                               "rents its hall for 120 zł per hour", entity_kind="organization"))
        self.f4 = self.add_ok(SACZ_URL, fact("Hala MOSiR", "price per hour", "90 zł",
                                             "costs 90 zł per hour on weekdays", entity_kind="organization"))
        self.assertEqual([self.f1, self.f2, self.f3, self.f4], ["F1", "F2", "F3", "F4"])

    # -- CLI wrappers

    def topics(self) -> list[str]:
        return cli("topics", self.folder)

    def place(self, items) -> list[str]:
        return cli("place", self.folder, stdin=json.dumps(items, ensure_ascii=False))

    def place_ok(self, items) -> None:
        items = items if isinstance(items, list) else [items]
        self.assertEqual(self.place(items), [f"ok {i['id']}" for i in items])

    def rejected(self, item) -> str:
        out = self.place(item)
        self.assertEqual(len(out), 1, out)
        self.assertTrue(out[0].startswith(f"rejected {item['id']}: "), out)
        return out[0]

    def place_all(self) -> None:
        """F1, F2 general; F3 example of F1 in Kraków; F4 example-only in Nowy Sącz."""
        self.topics()
        self.place_ok([general("F1"), general("F2", WHO_TOPIC),
                       example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1"),
                       example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST)])

    # -- files

    @property
    def wiki(self) -> Path:
        return self.folder / "research" / "wiki"

    def page(self, slug: str) -> str:
        return (self.wiki / f"{slug}.md").read_text(encoding="utf-8")

    def index(self) -> str:
        return (self.wiki / "index.md").read_text(encoding="utf-8")

    def topic_pages(self) -> dict[str, str]:
        return {p.stem: p.read_text(encoding="utf-8") for p in sorted(self.wiki.glob("*.md")) if p.name != "index.md"}

    def base_files(self) -> list[Path]:
        r = self.folder / "research"
        return [p for p in r.rglob("*.json") if "sources" not in p.relative_to(r).parts and "wiki" not in
                p.relative_to(r).parts]

    def edit_base(self, city: str, change) -> None:
        total = 0
        for p in self.base_files():
            data, n = edit_city_objects(json.loads(p.read_text(encoding="utf-8")), city, change)
            if n:
                p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            total += n
        self.assertGreater(total, 0, f"no object of the base holds the city «{city}»")


def part(text: str, heading: str) -> list[str]:
    """The lines under `heading` (a whole line) up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    if heading not in lines:
        return []
    level = len(heading) - len(heading.lstrip("#"))
    after = lines[lines.index(heading) + 1:]
    end = next((i for i, line in enumerate(after)
                if line.startswith("#") and len(line) - len(line.lstrip("#")) <= level), len(after))
    return after[:end]


def gate(module: str, func: str):
    _gate_paths()
    mod = __import__(module)
    return getattr(mod, func)


# ================================================================ topics

class Topics(WikiCase):
    def test_the_first_call_seeds_one_topic_per_goal(self):
        # condition 1: the wiki is organised by what the brief asked
        self.assertEqual(self.topics(), [
            f"- {PRICE_TOPIC}: Hall prices (0 facts)",
            f"- {WHO_TOPIC}: Who books a hall (0 facts)",
            f"- {BRING_TOPIC}: What to bring (0 facts)",
        ])

    def test_seeding_happens_once(self):
        self.topics()
        self.assertEqual(cli("topic", self.folder, "Opening hours"), ["ok opening-hours"])
        out = self.topics()
        self.assertEqual(len(out), 4, out)
        self.assertEqual(len([line for line in out if line.startswith(f"- {PRICE_TOPIC}:")]), 1, out)

    def test_topic_adds_and_says_exists_for_a_title_already_there(self):
        self.topics()
        self.assertEqual(cli("topic", self.folder, "Opening Hours of Halls"), ["ok opening-hours-of-halls"])
        self.assertEqual(cli("topic", self.folder, "Opening Hours of Halls"), ["exists opening-hours-of-halls"])
        self.assertEqual(cli("topic", self.folder, "Who books a hall"), [f"exists {WHO_TOPIC}"])
        self.assertIn("- opening-hours-of-halls: Opening Hours of Halls (0 facts)", self.topics())

    def test_the_count_is_the_facts_placed_on_the_topic(self):
        self.topics()
        self.place_ok([general("F1"), general("F2", WHO_TOPIC)])
        out = self.topics()
        self.assertIn(f"- {PRICE_TOPIC}: Hall prices (1 facts)", out)
        self.assertIn(f"- {WHO_TOPIC}: Who books a hall (1 facts)", out)
        self.assertIn(f"- {BRING_TOPIC}: What to bring (0 facts)", out)


# ================================================================ pending and place

class Pending(WikiCase):
    def test_every_new_fact_is_pending(self):
        out = cli("pending", self.folder)
        self.assertEqual([line.split()[0] for line in out], ["F1", "F2", "F3", "F4"], out)

    def test_a_placed_fact_is_no_longer_pending_and_none_at_the_end(self):
        self.topics()
        self.place_ok(general("F1"))
        self.assertEqual([line.split()[0] for line in cli("pending", self.folder)], ["F2", "F3", "F4"])
        self.place_all()
        self.assertEqual(cli("pending", self.folder), ["none"])

    def test_a_fact_added_later_is_pending(self):
        self.place_all()
        self.add_ok(PRICES_URL, fact("Hall booking", "lead time", "a week ahead", "A booking is made a week ahead",
                                     kind="claim"))
        self.assertEqual([line.split()[0] for line in cli("pending", self.folder)], ["F5"])


class Place(WikiCase):
    def setUp(self):
        super().setUp()
        self.topics()

    # condition 1: a one-venue fact stands as an example with place and city

    def test_general_and_both_kinds_of_example_are_accepted(self):
        self.assertEqual(self.place([general("F1"), general("F2", WHO_TOPIC),
                                     example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1"),
                                     example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST)]),
                         ["ok F1", "ok F2", "ok F3", "ok F4"])

    def test_one_object_not_in_an_array(self):
        self.assertEqual(self.place(general("F1")), ["ok F1"])

    def test_example_of_a_general_placed_earlier_in_the_same_array(self):
        self.assertEqual(self.place([general("F1"), example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1")]),
                         ["ok F1", "ok F3"])

    def test_one_line_per_item_in_order(self):
        out = self.place([general("F99"), general("F1"), general("F2", "no-such-topic")])
        self.assertEqual(len(out), 3, out)
        self.assertTrue(out[0].startswith("rejected F99: "), out)
        self.assertEqual(out[1], "ok F1")
        self.assertTrue(out[2].startswith("rejected F2: "), out)

    def test_unknown_id_or_topic(self):
        self.rejected(general("F99"))
        self.rejected(general("F1", "no-such-topic"))

    def test_role_must_be_general_or_example(self):
        self.rejected({"id": "F1", "topic": PRICE_TOPIC, "role": "case"})
        self.rejected({"id": "F1", "topic": PRICE_TOPIC})

    def test_a_general_carries_no_example_fields(self):
        for extra in ({"place": "Ośrodek Wierzba"}, {"city": "Kraków"}, {"example_of": "F2"},
                      {"illustrates": ROOM_COST}):
            with self.subTest(extra):
                self.rejected(dict(general("F3"), **extra))
        self.assertEqual([line.split()[0] for line in cli("pending", self.folder)], ["F1", "F2", "F3", "F4"])

    def test_an_example_needs_place_and_city(self):
        self.place_ok(general("F1"))
        no_place = example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1")
        del no_place["place"]
        for item in (no_place, example("F3", "", "Kraków", example_of="F1")):
            with self.subTest(item):
                self.rejected(item)

    def test_an_example_whose_city_no_page_gives_stays_an_example(self):
        # The city is optional: a place whose pages never name its city is still one case, never a general fact.
        self.place_ok(general("F1"))
        no_city = example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1")
        del no_city["city"]
        self.place_ok(no_city)
        self.place_ok([general("F2", WHO_TOPIC), example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST)])
        cli("finish", self.folder)
        self.assertIn("example: Ośrodek Wierzba, city not stated by the sources", self.page(PRICE_TOPIC))
        self.assertIn("the city of these examples, no source page gives it: Ośrodek Wierzba", self.index())

    def test_a_fact_about_one_place_is_never_general_unless_the_brief_is_about_it(self):
        self.rejected(general("F3"))  # F3 is about Ośrodek Wierzba, an organization the brief does not name

    def test_an_example_needs_exactly_one_of_example_of_and_illustrates(self):
        self.place_ok(general("F1"))
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków"))
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1", illustrates=ROOM_COST))

    def test_the_city_is_found_on_the_page_ignoring_case_and_inflection(self):
        self.place_ok(general("F1"))
        # «Kraków» is on the page only as «w Krakowie», «Nowy Sącz» only as «w Nowym Sączu»
        self.place_ok(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1"))
        self.place_ok(example("F3", "Ośrodek Wierzba", "KRAKÓW", example_of="F1"))
        self.place_ok(example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST))

    def test_a_city_not_on_the_page_is_rejected(self):
        self.place_ok(general("F1"))
        self.rejected(example("F3", "Ośrodek Wierzba", "Gdańsk", example_of="F1"))
        # every word of the city must be on the page: the Wierzba page has «Nowy Targ», not «Sącz»
        self.rejected(example("F3", "Ośrodek Wierzba", "Nowy Sącz", example_of="F1"))
        # the city is looked for in the fact's own page, not in another saved page
        self.rejected(example("F4", "Hala MOSiR", "Kraków", illustrates=ROOM_COST))

    def test_example_of_must_be_a_general_of_the_same_topic(self):
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1"))  # F1 not placed yet
        self.place_ok(general("F2", WHO_TOPIC))
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F2"))  # general of another topic
        self.place_ok(example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST))
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F4"))  # an example, not a general
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F99"))  # no such fact
        self.rejected(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F3"))  # itself

    def test_placing_again_replaces_the_placement(self):
        self.place_ok([general("F1"), example("F3", "Ośrodek Wierzba", "Kraków", illustrates=ROOM_COST)])
        self.place_ok(example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1"))
        self.place_ok([general("F2", WHO_TOPIC), example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST)])
        self.assertEqual(cli("pending", self.folder), ["none"])
        cli("finish", self.folder)
        page = self.page(PRICE_TOPIC)
        self.assertEqual(len(re.findall(r"\bF3\b", page)), 1, page)
        self.assertTrue(any(line.startswith("  - F3 ") for line in page.splitlines()), page)

    def test_a_general_that_examples_point_to_cannot_become_an_example(self):
        self.place_ok([general("F1"), example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1")])
        self.rejected(example("F1", "Somewhere", "Kraków", illustrates=ROOM_COST))
        self.place_ok(general("F1"))  # moving it as a general stays allowed


# ================================================================ finish and the pages

class FinishRefuses(WikiCase):
    # condition 2: every fact is placed before finish
    def test_finish_refuses_while_a_fact_is_unplaced_and_writes_nothing(self):
        self.topics()
        self.place_ok([general("F1"), general("F2", WHO_TOPIC)])
        out = cli("finish", self.folder)
        self.assertTrue(out and out[0].startswith("refused"), out)
        text = "\n".join(out)
        self.assertRegex(text, r"\bF3\b")
        self.assertRegex(text, r"\bF4\b")
        self.assertNotRegex(text, r"\bF1\b")
        self.assertFalse(self.wiki.exists())
        self.assertFalse((self.folder / "FACTS.md").exists())

    def test_finish_with_no_placement_at_all_refuses(self):
        out = cli("finish", self.folder)
        self.assertTrue(out and out[0].startswith("refused"), out)
        self.assertFalse(self.wiki.exists())


class Pages(WikiCase):
    """After `finish` on F1..F4 placed by place_all, plus a gap."""

    def setUp(self):
        super().setUp()
        self.place_all()
        self.assertEqual(cli("gap", self.folder, stdin="How long a booking can be cancelled"), ["ok"])
        cli("finish", self.folder)

    def test_finish_writes_the_wiki_and_no_dossier(self):
        self.assertTrue((self.wiki / "index.md").is_file())
        self.assertEqual(set(self.topic_pages()), {PRICE_TOPIC, WHO_TOPIC})  # no page for a topic with no facts
        self.assertFalse((self.folder / "FACTS.md").exists())

    def test_the_topic_page_with_general_facts_and_their_examples(self):
        # condition 1: the example stands under the general fact it illustrates, with place and city
        page = self.page(PRICE_TOPIC)
        lines = page.splitlines()
        self.assertEqual(lines[0], "# Hall prices")
        gen = part(page, "## General")
        self.assertIn("### Sports hall rental (product)", gen, page)
        f1 = f"- F1 price per hour: 80 zł — official: {PRICES_URL}"
        self.assertIn(f1, gen, page)
        f3 = f"  - F3 price per hour: 120 zł · example: Ośrodek Wierzba, Kraków — official: {WIERZBA_URL}"
        self.assertEqual(gen[gen.index(f1) + 1], f3, page)
        self.assertLess(gen.index("### Sports hall rental (product)"), gen.index(f1))

    def test_examples_only_grouped_by_what_they_illustrate(self):
        page = self.page(PRICE_TOPIC)
        only = part(page, "## Examples only")
        self.assertIn(f"### {ROOM_COST}", only, page)
        f4 = f"- F4 price per hour: 90 zł · example: Hala MOSiR, Nowy Sącz — official: {SACZ_URL}"
        self.assertIn(f4, part(page, f"### {ROOM_COST}"), page)
        self.assertNotRegex("\n".join(part(page, "## General")), r"\bF4\b")

    def test_a_claim_carries_its_quote(self):
        page = self.page(WHO_TOPIC)
        self.assertEqual(page.splitlines()[0], "# Who books a hall")
        lines = [line for line in part(page, "## General") if line.startswith("- F2 ")]
        self.assertEqual(len(lines), 1, page)
        self.assertIn("who books: clubs and schools", lines[0])
        self.assertIn("«Halls are booked by clubs and schools»", lines[0])
        self.assertTrue(lines[0].endswith(f"— official: {PRICES_URL}"), lines[0])

    def test_the_index(self):
        idx = self.index()
        self.assertEqual(idx.splitlines()[0], "# Research wiki")
        rows = [line for line in part(idx, "## Topics") if line.startswith("- ")]
        self.assertEqual(len(rows), 2, idx)
        price = [r for r in rows if f"]({PRICE_TOPIC}.md)" in r]
        self.assertEqual(len(price), 1, rows)
        m = re.fullmatch(r"- \[Hall prices\]\(" + re.escape(PRICE_TOPIC)
                         + r"\.md\) — (\d+) facts, (\d+) examples", price[0])
        self.assertTrue(m, price[0])
        self.assertIn(int(m.group(1)), (1, 3), price[0])  # the general fact, or every fact on the page
        self.assertEqual(int(m.group(2)), 2, price[0])
        self.assertIn(f"- [Who books a hall]({WHO_TOPIC}.md) — 1 facts, 0 examples", rows)
        self.assertFalse([r for r in rows if BRING_TOPIC in r], rows)
        for heading in ("## Sources", "## Not found"):  # «Left out» is checked where a fact was dropped
            self.assertIn(heading, idx.splitlines())

    def test_sources_and_not_found(self):
        idx = self.index()
        src = "\n".join(part(idx, "## Sources"))
        for url in (PRICES_URL, WIERZBA_URL, SACZ_URL):
            self.assertIn(url, src)
        nf = [line for line in part(idx, "## Not found") if line.startswith("- ")]
        self.assertIn("- How long a booking can be cancelled", nf, idx)
        # an «Examples only» group: no general fact was found for it, and the example's city is named
        group = [line for line in nf if ROOM_COST.lower() in line.lower()]
        self.assertEqual(len(group), 1, idx)
        self.assertIn("Nowy Sącz", group[0])

    def test_every_kept_fact_stands_exactly_once_across_the_pages(self):
        # condition 2: a fact never stands on two pages
        joined = "\n".join(self.topic_pages().values())
        for fid in ("F1", "F2", "F3", "F4"):
            self.assertEqual(len(re.findall(rf"\b{fid}\b", joined)), 1, f"{fid}:\n{joined}")


class DroppedGeneral(WikiCase):
    """A general fact dropped in a conflict: its example moves to «Examples only»."""

    def setUp(self):
        super().setUp()
        self.f5 = self.add_ok(FORUM_URL, fact("Sports hall rental", "price per hour", "100 zł",
                                              "an hour of a school sports hall costs about 100 zł",
                                              source_kind="review"))
        self.topics()
        self.place_ok([general("F1"), general("F5"), general("F2", WHO_TOPIC),
                       example("F3", "Ośrodek Wierzba", "Kraków", example_of="F5"),
                       example("F4", "Hala MOSiR", "Nowy Sącz", illustrates=ROOM_COST)])
        cli("finish", self.folder)

    def test_the_example_of_a_dropped_fact_stands_under_examples_only(self):
        page = self.page(PRICE_TOPIC)
        self.assertNotRegex(page, r"\bF5\b")
        self.assertNotRegex("\n".join(part(page, "## General")), r"\bF3\b")
        only = part(page, "## Examples only")
        line = f"- F3 price per hour: 120 zł · example: Ośrodek Wierzba, Kraków — official: {WIERZBA_URL}"
        self.assertIn(line, only, page)

    def test_the_dropped_fact_is_left_out_with_its_reason(self):
        left = [line for line in part(self.index(), "## Left out") if re.search(r"\bF5\b", line)]
        self.assertEqual(len(left), 1, self.index())
        self.assertIn("conflict: weaker source", left[0])
        joined = "\n".join(self.topic_pages().values())
        for fid in ("F1", "F2", "F3", "F4"):
            self.assertEqual(len(re.findall(rf"\b{fid}\b", joined)), 1, f"{fid}:\n{joined}")


# ================================================================ gate wiki-placed (conditions 2 and 4)

class WikiPlacedGate(WikiCase):
    def run_gate(self):
        return gate("wiki_placed", "gate_wiki_placed")(self.folder)

    def test_before_the_wiki_exists_nothing_fails(self):
        self.assertEqual(self.run_gate(), [])

    def test_right_after_finish_it_passes(self):
        self.place_all()
        cli("finish", self.folder)
        self.assertEqual(self.run_gate(), [])

    def test_a_fact_without_placement_fails_once_the_wiki_exists(self):
        self.place_all()
        cli("finish", self.folder)
        self.add_ok(PRICES_URL, fact("Hall booking", "lead time", "a week ahead", "A booking is made a week ahead",
                                     kind="claim"))
        fs = self.run_gate()
        self.assertTrue(fs)
        self.assertEqual({f.gate for f in fs}, {"wiki-placed"})
        self.assertTrue(any(re.search(r"\bF5\b", f.line()) for f in fs), [f.line() for f in fs])

    def test_a_page_edited_by_hand_fails(self):
        self.place_all()
        cli("finish", self.folder)
        p = self.wiki / f"{PRICE_TOPIC}.md"
        p.write_text(p.read_text(encoding="utf-8").replace("120 zł", "110 zł"), encoding="utf-8")
        self.assertIn("wiki-placed", [f.gate for f in self.run_gate()])

    def test_a_fact_moved_by_hand_to_a_second_page_fails(self):
        self.place_all()
        cli("finish", self.folder)
        line = f"- F1 price per hour: 80 zł — official: {PRICES_URL}"
        p = self.wiki / f"{WHO_TOPIC}.md"
        p.write_text(p.read_text(encoding="utf-8") + line + "\n", encoding="utf-8")
        self.assertIn("wiki-placed", [f.gate for f in self.run_gate()])

    def test_the_index_edited_by_hand_fails(self):
        self.place_all()
        cli("finish", self.folder)
        p = self.wiki / "index.md"
        p.write_text(p.read_text(encoding="utf-8") + "- [Extra](extra.md) — 1 facts, 0 examples\n",
                     encoding="utf-8")
        self.assertIn("wiki-placed", [f.gate for f in self.run_gate()])

    def test_a_placement_changed_after_finish_makes_it_stale_until_finish_again(self):
        self.place_all()
        cli("finish", self.folder)
        self.place_ok(general("F2"))  # moved to the price topic
        self.assertIn("wiki-placed", [f.gate for f in self.run_gate()])
        cli("finish", self.folder)
        self.assertEqual(self.run_gate(), [])


# ================================================================ gate case-anchored (condition 4)

class CaseAnchoredGate(WikiCase):
    def setUp(self):
        super().setUp()
        self.place_all()

    def run_gate(self):
        return gate("case_anchored", "gate_case_anchored")(self.folder)

    def test_a_base_built_through_place_passes(self):
        self.assertEqual(self.run_gate(), [])
        cli("finish", self.folder)
        self.assertEqual(self.run_gate(), [])

    def test_a_folder_with_no_fact_base_passes(self):
        other = Path(self.tmp) / "empty"
        other.mkdir()
        (other / "BRIEF.md").write_text(BRIEF, encoding="utf-8")
        self.assertEqual(gate("case_anchored", "gate_case_anchored")(other), [])

    def assert_fails_for(self, fid: str):
        fs = self.run_gate()
        self.assertTrue(fs)
        self.assertEqual({f.gate for f in fs}, {"case-anchored"})
        self.assertTrue(any(re.search(rf"\b{fid}\b", f.line()) for f in fs), [f.line() for f in fs])

    def test_a_fact_about_one_place_turned_general_by_hand_fails(self):
        self.edit_base("Kraków", lambda d: {k: v for k, v in d.items()
                                            if k not in ("place", "city", "example_of", "illustrates")} | {"role": "general"})
        self.assert_fails_for("F3")

    def test_an_example_without_place_fails(self):
        self.edit_base("Kraków", lambda d: {k: v for k, v in d.items() if v != "Ośrodek Wierzba"})
        self.assert_fails_for("F3")

    def test_a_city_not_on_the_source_page_fails(self):
        self.edit_base("Kraków", lambda d: {k: ("Gdańsk" if v == "Kraków" else v) for k, v in d.items()})
        self.assert_fails_for("F3")

    def test_example_of_pointing_to_a_general_of_another_topic_fails(self):
        self.edit_base("Kraków", lambda d: {k: ("F2" if v == "F1" else v) for k, v in d.items()})
        self.assert_fails_for("F3")

    def test_example_of_pointing_to_an_example_fails(self):
        self.edit_base("Kraków", lambda d: {k: ("F4" if v == "F1" else v) for k, v in d.items()})
        self.assert_fails_for("F3")


# ================================================================ gate plan-case-marked (condition 3)

PLAN = """# Plan

- S1 · **Prices** · what an hour of a hall costs · 9 lines
  - S1.1 · **The usual price** · the price in most towns · 9 lines
    - S1.1.e1 · paragraph · {e1} · facts: {f1} · 3 lines
    - S1.1.e2 · paragraph · {e2} · facts: {f2} · 3 lines
- S2 · **Booking** · who books a hall · 3 lines
  - S2.1 · **Who books** · clubs and schools · 3 lines
    - S2.1.e1 · paragraph · clubs and schools book the halls · facts: F2 · 3 lines
"""


class PlanCaseMarkedGate(WikiCase):
    def setUp(self):
        super().setUp()
        self.place_all()
        cli("finish", self.folder)

    def run_gate(self):
        return gate("plan_case_marked", "gate_plan_case_marked")(self.folder)

    def plan(self, e1="an hour of a school hall costs from 80 zł", f1="F1",
             e2="an hour of a school hall costs from 80 zł", f2="F1") -> None:
        (self.folder / "PLAN.md").write_text(PLAN.format(e1=e1, f1=f1, e2=e2, f2=f2), encoding="utf-8")

    def test_elements_with_only_general_facts_pass(self):
        self.plan()
        self.assertEqual(self.run_gate(), [])

    def test_an_example_used_without_saying_so_fails(self):
        self.plan(e2="an hour of a hall costs 120 zł", f2="F1, F3")
        fs = self.run_gate()
        self.assertTrue(fs)
        self.assertEqual({f.gate for f in fs}, {"plan-case-marked"})
        self.assertTrue(any("S1.1.e2" in f.line() for f in fs), [f.line() for f in fs])
        self.assertFalse(any("S1.1.e1" in f.line() for f in fs), [f.line() for f in fs])

    def test_saying_example_without_the_city_fails(self):
        self.plan(e2="an example: an hour at Ośrodek Wierzba costs 120 zł", f2="F1, F3")
        self.assertIn("plan-case-marked", [f.gate for f in self.run_gate()])

    def test_naming_the_city_without_the_word_example_fails(self):
        self.plan(e2="in Kraków an hour at Ośrodek Wierzba costs 120 zł", f2="F1, F3")
        self.assertIn("plan-case-marked", [f.gate for f in self.run_gate()])

    def test_the_word_example_and_the_city_pass(self):
        self.plan(e2="an example from Kraków: an hour at Ośrodek Wierzba costs 120 zł", f2="F1, F3")
        self.assertEqual(self.run_gate(), [])

    def test_an_examples_only_fact_is_checked_too(self):
        self.plan(e1="an hour of a hall costs 90 zł on weekdays", f1="F4")
        self.assertIn("plan-case-marked", [f.gate for f in self.run_gate()])
        self.plan(e1="for example in Nowy Sącz an hour costs 90 zł on weekdays", f1="F4")
        self.assertEqual(self.run_gate(), [])

    def test_no_research_base_passes(self):
        other = Path(self.tmp) / "no-research"
        other.mkdir()
        (other / "BRIEF.md").write_text(BRIEF, encoding="utf-8")
        (other / "PLAN.md").write_text(PLAN.format(e1="a", f1="F3", e2="b", f2="F4"), encoding="utf-8")
        self.assertEqual(gate("plan_case_marked", "gate_plan_case_marked")(other), [])


# ================================================================ the gates run, and the stages read the wiki

class Wiring(unittest.TestCase):
    def test_the_three_gates_are_on_with_their_scripts(self):
        rows = {}
        for line in LIBRARY.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0] in ("wiki-placed", "case-anchored", "plan-case-marked"):
                rows[cells[0]] = cells
        for name, script in (("wiki-placed", "scripts/wiki_placed.py"), ("case-anchored", "scripts/case_anchored.py"),
                             ("plan-case-marked", "scripts/plan_case_marked.py")):
            with self.subTest(name):
                self.assertIn(name, rows)
                self.assertEqual(rows[name][2], "on")
                self.assertIn(script, rows[name][3])

    def test_the_planner_and_the_writer_read_the_wiki(self):
        # condition 1: after a research run the planner and the writer read research/wiki/
        for stage in ("plan", "writer"):
            with self.subTest(stage):
                text = (ROOT / "skills" / stage / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn("research/wiki", text)

    def test_the_research_skill_places_every_fact(self):
        text = (ROOT / "skills" / "research" / "SKILL.md").read_text(encoding="utf-8")
        for needle in ("R place", "R pending", "R topics"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()


# ================================================================ review fixes (2026-12-04)
class ReviewFixes(WikiCase):
    def test_two_cyrillic_topics_get_two_slugs(self):
        a = cli("topic", self.folder, "Как выбрать зал для йоги")
        b = cli("topic", self.folder, "Сколько стоит час аренды")
        self.assertTrue(a[0].startswith("ok ") and b[0].startswith("ok "), (a, b))
        self.assertNotEqual(a[0], b[0])
        self.assertTrue(cli("topic", self.folder, "Как выбрать зал для йоги")[0].startswith("exists "))

    def test_removing_a_general_fact_with_examples_does_not_block_finish(self):
        self.place_all()
        cli("remove", self.folder, "F1", "--reason", "does not hold")
        out = "\n".join(cli("finish", self.folder))
        self.assertNotIn("refused", out, out)
        self.assertIn("F3", self.page(PRICE_TOPIC))

    def test_a_general_with_examples_cannot_move_to_another_topic(self):
        self.topics()
        self.place_ok([general("F1"), example("F3", "Ośrodek Wierzba", "Kraków", example_of="F1")])
        self.rejected(general("F1", WHO_TOPIC))


class ListShowsPlacement(WikiCase):
    def test_list_shows_where_each_fact_stands(self):
        self.place_all()
        out = "\n".join(cli("list", self.folder))
        self.assertRegex(out, r"F1 .* · hall-prices general")
        self.assertRegex(out, r"F3 .* · hall-prices example: Ośrodek Wierzba, Kraków → F1")

    def test_a_topic_called_index_keeps_the_wiki_index(self):
        out = cli("topic", self.folder, "Index")
        self.assertNotEqual(out, ["ok index"])


class NameOnPage(unittest.TestCase):
    def setUp(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "gates" / "lib"))
        import facts
        self.f = facts

    def test_an_inflected_city_counts_and_a_longer_word_does_not(self):
        self.assertTrue(self.f.city_on_page("Kraków", "Sala w Krakowie"))
        self.assertTrue(self.f.city_on_page("Nowy Sącz", "hala w Nowym Sączu"))
        self.assertFalse(self.f.city_on_page("Kraków", "Warszawa, ul. Krakowska 5"))

    def test_a_name_of_common_words_is_not_named_by_a_brief_that_uses_them(self):
        self.assertFalse(self.f.name_on_page("Pottery Studio", "how to choose a pottery studio", proper=True))
        self.assertTrue(self.f.name_on_page("Pottery Studio", "an article about Pottery Studio in Gdańsk", proper=True))
        self.assertFalse(self.f.name_on_page("Studio Pottery", "a pottery studio", proper=True))
