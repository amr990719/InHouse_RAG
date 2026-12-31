"""The chunking agent, with a scripted model: what it tries, when it switches, what it reports."""

import json
import re
from dataclasses import replace
from uuid import uuid4

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.rag.autopilot import (
    Autopilot,
    Marks,
    Passage,
    Profile,
    Result,
    Trial,
    _long_answer,
    best_of,
    by_rule,
    chance,
    check,
    compare,
    make_long_question,
    make_question,
    next_recipe,
    passages,
    review,
    same_answer,
    sample,
    spread,
    write_exam,
)
from app.rag.blocks import Parsed, read_document
from app.rag.rank import Keywords
from app.rag.recipes import FIXED, Piece, Recipe, cut

ANIMALS = (
    "zebra otter falcon badger lynx heron beaver marten stork newt "
    "viper ibex crane mole raven toad elk swan wolf bison"
).split()
BOOK = "\n\n".join(
    f"## Rule {i}: {a}\nEvery visitor of the {a} house pays exactly {100 + i} coins at the gate. "
    + f"The guard of the {a} house writes the name into a green book and keeps it for a year. " * 3
    for i, a in enumerate(ANIMALS)
)


class Scripted(BaseChatModel):
    """Writes a question for each passage, answers with the excerpts and grades everything 1."""

    broken: bool = False

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(self, messages: list[BaseMessage], *a: object, **k: object) -> ChatResult:
        system, user = str(messages[0].content), str(messages[1].content)
        if self.broken:
            text = "Sorry, I cannot do that."
        elif "test questions" in system:
            animal = re.search(r"visitor of the (\w+) house", user)
            price = re.search(r"exactly (\d+ coins)", user)
            data = {}
            if animal and price:
                ask = f"What does a visitor of the {animal[1]} house pay?"
                data = {"question": ask, "quote": price[1]}
            text = f"Here it is: {json.dumps(data)}"
        elif "copy the shortest words" in system:
            animal = re.search(r"visitor of the (\w+) house pay", user)
            price = re.search(rf"visitor of the {animal[1]} house pays exactly (\d+ coins)", user)
            text = price[1] if price else "NONE"
        elif "RIGHT or WRONG" in system:
            text = "WRONG" if "everything this passage says" in user else "RIGHT"
        elif "grade" in system:
            text = '{"correct": 1, "complete": 1, "grounded": 1}'
        else:
            text = "It costs 100 coins, or 777 coins."
        return ChatResult(generations=[ChatGeneration(message=AIMessage(text))])


def _agent(**k: object) -> Autopilot:
    return Autopilot(
        Scripted(**k), DeterministicFakeEmbedding(size=16), questions=20, max_seconds=60
    )


async def test_the_agent_tests_and_reports() -> None:
    doc = read_document(BOOK.encode(), "zoo.md")
    steps: list[str] = []

    async def on_step(text: str) -> None:
        steps.append(text)

    r = await _agent().run(doc, on_step)
    rep = r.report
    assert r.status in ("kept", "improved") and rep["checks"]["text_kept"] == 1.0
    assert rep["questions"] == {"practice": 10, "aside": 10}
    assert rep["trials"][0]["label"] == by_rule(doc).recipe.label
    assert sum(t["chosen"] for t in rep["trials"]) == 1
    assert rep["found"]["of"] == 10 and rep["found"]["now"] >= 8  # keywords find the animal
    assert rep["answers"]["now"]["questions"] == 6
    assert rep["answers"]["now"]["grounded"] == 0  # 777 is in no excerpt, whatever the grader says
    assert steps[0].startswith("Writing test questions")


async def test_without_usable_questions_the_first_split_stays() -> None:
    r = await _agent(broken=True).run(read_document(BOOK.encode(), "zoo.md"))
    assert r.status == "rule" and "too few" in r.report["note"]
    short = await _agent().run(read_document(b"# A\n\nOne line.", "a.md"))
    assert short.status == "rule" and "short enough" in short.report["note"]


def test_a_question_is_only_used_with_a_real_answer() -> None:
    p = Passage("Zoo > Rule 1", "Visitors pay 101 coins at the gate. Dogs stay outside the gate.")
    whole = "visitorspay101coinsatthegatedogsstayoutsidethegate"
    q = lambda **d: make_question(p, json.dumps(d), whole)  # noqa: E731
    good = q(question="What does the entry cost?", quote="101 coins")
    assert good is not None and good.needles == ("101coins",)
    assert q(question="What does the entry cost?", quote="99 coins") is None  # not in the passage
    assert q(question="What does the passage say about entry?", quote="101 coins") is None
    assert q(question="", quote="101 coins") is None
    assert make_question(p, "no json", whole) is None
    # "the gate" is there twice: neighbours make it unique, so the wrong place does not count
    twice = q(question="Where do dogs have to wait?", quote="the gate")
    assert twice is None or whole.count(twice.needles[0]) == 1
    row = make_question(
        Passage("staff", "id: E7; role: Clerk", "E7"),
        '{"question": "What is the role of E7?", "quote": "Clerk"}', "",
    )  # fmt: skip
    assert row is not None and row.needles == ("clerk", "e7")  # the right row, not any clerk


def test_a_question_must_not_give_its_answer_away() -> None:
    text = "Goals: Increase Market Share in Southeast Asia. Weekly work may reach up to 60 hours."
    p, whole = Passage("Plan", text), "".join(c for c in text.casefold() if c.isalnum())
    q = lambda **d: make_question(p, json.dumps(d), whole)  # noqa: E731
    echo = "What is the goal for increasing the market share in Southeast Asia?"
    assert q(question=echo, quote="Increase Market Share in Southeast Asia") is None
    # the number is new, although every other word of the answer is in the question
    assert q(question="Up to how many hours may weekly work reach?", quote="up to 60 hours")


def test_the_same_answer_in_other_words() -> None:
    assert same_answer("26 weeks", "26 weeks of paid leave") and same_answer(
        "$2 million", "$2 Million"
    )
    assert not same_answer("10 hours", "8 hours") and not same_answer("", "8 hours")


class Reviewer(Scripted):
    """Copies a price for every place; says whether a second one fits the question."""

    fits: str = "WRONG"

    def _generate(self, messages: list[BaseMessage], *a: object, **k: object) -> ChatResult:
        system, user = str(messages[0].content), str(messages[1].content)
        price = re.search(r"\d+ coins", user)
        text = self.fits if "RIGHT or WRONG" in system else price[0] if price else "NONE"
        return ChatResult(generations=[ChatGeneration(message=AIMessage(text))])


async def test_a_question_with_two_right_answers_is_thrown_away() -> None:
    own, other = Passage("Zoo", "Adults pay 9 coins."), Passage("Zoo", "Children pay 4 coins.")
    again, whole = (
        Passage("Zoo", "Price list: 9 coins"),
        "adultspay9coinschildrenpay4coinspricelist9coins",
    )
    q = make_question(own, '{"question": "What is the entry price?", "quote": "9 coins"}', whole)
    assert q is not None
    assert await review(Reviewer(fits="RIGHT"), q, [other], whole) is None
    kept = await review(
        Reviewer(fits="WRONG"), q, [other], whole
    )  # 4 coins answer another question
    assert kept is not None and kept.also == ()
    twice = await review(Reviewer(), q, [again], whole)  # the same answer: both places are right
    assert twice is not None and len(twice.also) == 1 and twice.also[0].endswith("9coins")
    assert await review(Reviewer(), replace(q, passage="No price here."), [], whole) is None


async def test_a_short_document_gets_several_questions_for_a_passage() -> None:
    class Curious(Scripted):
        def _generate(self, messages: list[BaseMessage], *a: object, **k: object) -> ChatResult:
            system, user = str(messages[0].content), str(messages[1].content)
            if "test questions" in system:
                n = 1 + user.count("house pay?")  # what was asked before is listed
                fact = ("one coin", "two coins", "three coins", "four coins")[n - 1]
                text = json.dumps(
                    {"question": f"What does house {n} of the house pay?", "quote": fact}
                )
            else:
                house = re.search(r"What does house (\d)", user)
                text = (
                    ("one coin", "two coins", "three coins", "four coins")[int(house[1]) - 1]
                    if house
                    else ""
                )
            return ChatResult(generations=[ChatGeneration(message=AIMessage(text))])

    doc = read_document(
        b"# Zoo\n\n"
        + b"House 1 pays one coin, house 2 two coins, " * 2
        + b"house 3 three coins, house 4 four coins.",
        "z.md",
    )
    fake = DeterministicFakeEmbedding(size=8)
    exam = await write_exam(Curious(), fake, doc, 3)
    assert [q.quote for q in exam] == ["one coin", "two coins", "three coins"]
    assert all(len(q.vector) == 8 for q in exam)
    assert await write_exam(Curious(), fake, doc, 3, lambda: False) == []  # no time, no question


RULES = (
    "Guests may bring a dog. It has to stay on a lead in every room of the house. The owner pays a "
    "deposit of 40 coins, which is returned on the last day if nothing is broken. Cats are welcome "
    "without a deposit, as long as they stay in the room of their owner at night."
)


def test_a_long_answer_starts_and_ends_with_a_sentence() -> None:
    law = (
        "Es gilt § 5 Abs. 1 Nr. 2 des Gesetzes. Der Urlaub vom 1. Mai bis zum 30. April wird voll "
        "angerechnet. Das Entgelt wird vor dem Antritt gezahlt. Ausnahmen regelt der Tarifvertrag "
        "nach Art. 7 dieses Gesetzes im Einzelnen. Weitere Regeln bestehen nicht."
    )
    starts = ("Es gilt", "Der Urlaub", "Das Entgelt", "Ausnahmen", "Weitere")
    for turn in range(9):
        lines = _long_answer(Passage("Gesetz", law), turn).split("\n")
        assert len(lines) >= 2 and all(x.startswith(starts) and x.endswith(".") for x in lines)


def test_a_long_answer_needs_all_its_parts() -> None:
    p = Passage("House rules", RULES)
    answer = _long_answer(p, 0)
    assert (
        answer.replace("\n", " ") in RULES
        and answer.count(".") >= 2
        and _long_answer(Passage("x", "One."), 0) == ""
    )
    q = make_long_question(p, '{"question": "Under what conditions are pets allowed?"}', answer)
    assert q is not None and q.quote == answer and all(len(b) == 20 for b in q.bits)
    assert make_long_question(p, '{"question": "What does the passage say?"}', answer) is None

    def marks(*texts: str) -> Marks:
        t = _trial(Recipe("window", 900), 0)
        t.pieces, t.vectors, t.words = (
            [Piece(x) for x in texts],
            [[1.0]] * len(texts),
            Keywords(texts),
        )
        return t.mark([q], [[1.0]])

    half = len(RULES) // 2
    assert marks(RULES).found == (True,)
    assert marks(RULES[:half], RULES[half:]).found == (True,)  # both halves are found: all is there
    lost = marks(RULES[:90], "Something else.")
    assert lost.found == (False,) and (lost.cut, lost.buried) == (1, 0)
    far = marks(*["Pets allowed under conditions. " * 80] * 2, RULES)
    assert far.found == (False,) and (far.cut, far.buried) == (0, 1)


async def test_a_long_answer_is_reviewed_with_a_verdict() -> None:
    p = Passage("House rules", RULES)
    q = make_long_question(p, '{"question": "Are pets allowed?"}', _long_answer(p, 0))
    assert q is not None
    assert await review(Reviewer(fits="RIGHT"), q, [], "") is q
    assert (
        await review(Reviewer(fits="WRONG"), q, [], "") is None
    )  # it does not answer the question
    assert await review(Reviewer(fits="RIGHT"), q, [Passage("x", "Pets too.")], "") is None


def test_a_table_row_is_named_by_a_value_of_its_own() -> None:
    from collections import Counter

    from app.rag.autopilot import _row_task

    row = "id: E7; name: Aadhya Patel; role: Clerk"
    common = Counter({"e7": 3, "aadhyapatel": 1, "clerk": 9})  # E7 also manages two people
    assert 'name "Aadhya Patel"' in _row_task(row, common, 1)
    assert "only this row has" in _row_task(row, Counter({"e7": 2, "aadhyapatel": 2}), 1)


def _trial(recipe: Recipe, found: int, cut_: int = 0, buried: int = 0) -> Trial:
    doc = read_document(BOOK.encode(), "zoo.md")
    marks = Marks((True,) * found + (False,) * (cut_ + buried), cut_, buried)
    pieces = cut(doc, recipe)
    return Trial(recipe, "", pieces, [], Keywords([]), check(doc, pieces), marks)


def test_the_next_recipe_follows_from_the_misses() -> None:
    p = Profile("md", 20_000, 1, 20, 0, 0, 900)
    first = Recipe("sections", 900)
    assert next_recipe(p, [_trial(first, 10)]) is None  # nothing missed: stop
    longer = next_recipe(p, [_trial(first, 5, cut_=5)])
    assert longer is not None and longer[0].size > 900 and "cut in two" in longer[1]
    shorter = next_recipe(p, [_trial(first, 5, buried=5)])
    assert shorter is not None and shorter[0].size < 900 and "too low" in shorter[1]
    # never the same recipe twice, and it ends
    trials = [_trial(first, 5, buried=5)]
    while (step := next_recipe(p, trials)) and len(trials) < 9:
        assert step[0] not in [t.recipe for t in trials]
        trials.append(_trial(step[0], 5, buried=5))
    assert len(trials) < 9
    assert best_of(trials) is trials[0]  # a tie never changes anything


def test_among_equally_good_new_splits_the_one_by_heading_wins() -> None:
    first = _trial(Recipe("window", 200), 3, buried=7)
    text, headed = _trial(Recipe("window", 400), 9), _trial(Recipe("sections", 900), 9)
    assert best_of([first, text, headed]) is headed


async def test_a_bad_first_split_is_noticed_and_repaired(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.rag import autopilot

    real = autopilot.by_rule

    def sabotaged(doc: Parsed, note: str | None = None) -> Result:  # tears prices from names
        return replace(real(doc, note), recipe=Recipe("window", 40, 0, False))

    monkeypatch.setattr(autopilot, "by_rule", sabotaged)
    r = await _agent().run(read_document(BOOK.encode(), "zoo.md"))
    first, chosen = r.report["trials"][0], next(t for t in r.report["trials"] if t["chosen"])
    assert r.status == "improved" and chosen["found"] > first["found"]
    assert "the first choice (running text, 40 characters) only" in r.reason


def test_a_win_has_to_be_more_than_chance() -> None:
    assert compare([True, False, False], [False, True, True]) == (2, 1)
    assert chance(4, 0) == 1 / 16 and chance(0, 0) == 1.0
    assert chance(3, 0) > 0.1 and chance(5, 1) > 0.1 and chance(6, 1) < 0.1


def test_a_split_that_loses_text_can_not_win() -> None:
    good, bad = _trial(Recipe("sections", 900), 5, buried=5), _trial(Recipe("sections", 400), 10)
    bad.checks = check(read_document(BOOK.encode(), "zoo.md"), bad.pieces[:3])
    assert not bad.checks.ok and best_of([good, bad]) is good


def test_passages_and_samples_are_spread_over_the_document() -> None:
    doc = read_document(BOOK.encode(), "zoo.md")
    ps = passages(doc)
    assert len(ps) == len(ANIMALS) and "Rule" in ps[0].where
    order = spread(20)
    assert sorted(order) == list(range(20))
    assert {i // 5 for i in order[:5]} == {0, 1, 2, 3}  # every quarter after five questions
    part = sample(doc, 3000)
    size = sum(len(b.text) for b in part.blocks)
    assert size < 9000 and any("bison" in b.text or "wolf" in b.text for b in part.blocks)
    assert sample(doc) is doc


@pytest.fixture
def org() -> object:
    return uuid4()


async def test_indexing_again_with_fewer_pieces_leaves_nothing_behind(org) -> None:  # type: ignore[no-untyped-def]
    from app.adapters.memory.file_storage import MemoryFileStorage
    from app.adapters.memory.vector_store import MemoryVectorStore
    from app.adapters.tenancy.bound import BoundFiles, BoundVectors
    from app.domain.models import Document
    from app.rag.ingest import ingest_document

    store, files = MemoryVectorStore(), MemoryFileStorage()
    await store.ensure_collection("c", 16)
    await files.put(f"{org}/p", BOOK.encode(), "text/markdown")
    doc = Document(id=uuid4(), owner_id=org, group_id=uuid4(), filename="zoo.md",
                   content_type="text/markdown", size_bytes=1, storage_path=f"{org}/p")  # fmt: skip
    bound = BoundVectors(store, "c", org, external=False)
    counts = []
    for recipe in (FIXED, Recipe("window", 1400), Recipe("sections", 400)):
        n = await ingest_document(
            doc, files=BoundFiles(files, org), vectors=bound,
            embeddings=DeterministicFakeEmbedding(size=16), recipe=recipe,
        )  # fmt: skip
        assert await bound.count(document_id=doc.id) == n  # chunks of the longer split are gone
        counts.append(n)
    assert counts[1] < counts[0]
