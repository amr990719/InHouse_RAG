"""Reading files as blocks, splitting them, and never losing text on the way."""

import io
import zipfile

import pytest

from app.rag.autopilot import by_rule, check, first_recipe, profile
from app.rag.blocks import read_document
from app.rag.parse import ParseError
from app.rag.rank import Keywords, best_first, fuse, outdone, rrf, tokens
from app.rag.recipes import FIXED, Recipe, cut

HANDBOOK = """# Handbook

Welcome to the company. This handbook explains how we work together.

## Leave

### Annual leave
Employees get 30 days of annual leave. Ask your manager two weeks before.

### Sick leave
Send a doctor's note after three days. Call before nine in the morning.

## Pay

| Grade | Salary |
|-------|--------|
| A | 40,000 |
| B | 55,000 |

```
# not a heading
```
"""


def test_markdown_headings_tables_and_code() -> None:
    doc = read_document(HANDBOOK.encode(), "staff_handbook-2025.md")
    assert doc.title == "staff handbook 2025"
    kinds = [(b.kind, b.level) for b in doc.blocks]
    assert kinds.count(("table", 0)) == 1 and kinds.count(("code", 0)) == 1
    assert [b.text for b in doc.blocks if b.kind == "heading"] == [
        "Handbook", "Leave", "Annual leave", "Sick leave", "Pay",
    ]  # fmt: skip


def test_pieces_say_what_they_are_about() -> None:
    doc = read_document(HANDBOOK.encode(), "h.md")
    pieces = cut(doc, Recipe("sections", 90))
    sick = next(p for p in pieces if "doctor's note" in p.text)
    assert sick.heading == "Handbook > Leave > Sick leave"
    assert sick.text.startswith("h > Handbook > Leave > Sick leave\n")
    assert "annual leave" not in sick.text  # its neighbour is another topic
    # short neighbours under one heading share a piece, each under its own subheading
    both = next(p for p in cut(doc, Recipe("sections", 900)) if "doctor's note" in p.text)
    assert "Leave > Annual leave\nEmployees get 30" in both.text and both.heading == "Handbook"


def test_a_long_table_repeats_its_column_names() -> None:
    rows = "\n".join(f"| item {i} | {i * 10} |" for i in range(60))
    doc = read_document(f"# T\n\n| Name | Price |\n|---|---|\n{rows}\n".encode(), "t.md")
    pieces = cut(doc, Recipe("sections", 300))
    assert len(pieces) > 3 and all("| Name | Price |" in p.text for p in pieces)
    assert check(doc, pieces).cut_rows == 0


@pytest.mark.parametrize("sep", [",", ";", "\t"])
def test_csv_rows_keep_their_column_names(sep: str) -> None:
    lines = [["emp_id", "full_name", "city"], ["E1", "Müller, Jörg", "Köln"], ["E2", "Amal", ""]]
    text = "\n".join(sep.join(f'"{x}"' for x in row) for row in lines)
    doc = read_document(text.encode("cp1252"), "staff.csv")
    assert [b.text for b in doc.blocks] == [
        "emp id: E1; full name: Müller, Jörg; city: Köln", "emp id: E2; full name: Amal",
    ]  # fmt: skip
    recipe, why = first_recipe(profile(doc))
    assert recipe.kind == "records" and "2 rows" in why
    assert [p.text for p in cut(doc, recipe)][0] == "staff\n" + doc.blocks[0].text


def _docx(body: str, styles: str = "") -> bytes:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")
        z.writestr("word/styles.xml", f"<w:styles {ns}>{styles}</w:styles>")
    return out.getvalue()


def test_word_headings_in_any_language_lists_and_tables() -> None:
    p = lambda t, pr="": f"<w:p><w:pPr>{pr}</w:pPr><w:r><w:t>{t}</w:t></w:r></w:p>"  # noqa: E731
    cell = lambda t: f"<w:tc>{p(t)}</w:tc>"  # noqa: E731
    row = lambda *t: f"<w:tr>{''.join(cell(x) for x in t)}</w:tr>"  # noqa: E731
    table = f"<w:tbl>{row('Rolle', 'Tage')}{row('A', '30')}</w:tbl>"
    body = p("Urlaub", '<w:pStyle w:val="berschrift1"/>') + p("Es gibt 30 Tage.") + table
    style = '<w:style w:styleId="berschrift1"><w:name w:val="heading 1"/></w:style>'
    doc = read_document(_docx(body, style), "regeln.docx")
    assert [(b.kind, b.text) for b in doc.blocks] == [
        ("heading", "Urlaub"), ("text", "Es gibt 30 Tage."),
        ("table", "| Rolle | Tage |\n| A | 30 |"),
    ]  # fmt: skip


def test_hostile_or_broken_word_files_are_refused() -> None:
    bomb = io.BytesIO()
    with zipfile.ZipFile(bomb, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
    for data in (bomb.getvalue(), b"not a zip", _docx("")[:40]):
        with pytest.raises(ParseError):
            read_document(data, "x.docx")


@pytest.mark.parametrize("name", ["a.md", "a.txt"])
@pytest.mark.parametrize(
    "recipe",
    [Recipe("sections", 200), Recipe("sections", 900), Recipe("window", 300, 60),
     Recipe("pages", 400), FIXED],
)  # fmt: skip
def test_no_recipe_loses_text(name: str, recipe: Recipe) -> None:
    long = "word " * 400 + ". " + "Ein langer Satz ohne Ende " * 40
    doc = read_document((HANDBOOK + "\n## Long\n\n" + long).encode(), name)
    assert check(doc, cut(doc, recipe)).kept >= 0.995


def test_a_document_of_headings_only_is_not_lost() -> None:
    doc = read_document(b"# One\n\n# Two\n\n# Three\n", "h.md")
    assert {"One", "Two", "Three"} <= set(
        " ".join(p.text for p in cut(doc, Recipe("sections", 900))).split()
    )
    assert by_rule(doc).report["checks"]["text_kept"] == 1.0


def test_underlined_headings_in_plain_text() -> None:
    doc = read_document(
        b"Guide\n=====\n\nIntro text here.\n\nNaming\n------\nUse words.\n", "g.txt"
    )
    assert [(b.text, b.level) for b in doc.blocks if b.kind == "heading"] == [
        ("Guide", 1),
        ("Naming", 2),
    ]


def test_keywords_find_codes_and_arabic_words() -> None:
    texts = [
        "The leave policy is generous",
        "Employee FINEMP1042 works in Sales",
        "سياسة الإجازات السنوية",
    ]
    k = Keywords(texts)
    assert k.ranking("what does finemp1042 do?") == [(1, 1.0)]
    assert k.ranking("الاجازات")[0][0] == 2  # another alef form, still the same word
    assert k.ranking("nothing matches zzz") == []
    assert tokens("Policies") == ["policie"] and tokens("إِجَازَة") == tokens("اجازة")
    assert fuse([[0, 1, 2], [2, 1]])[0] in (1, 2)


def test_chance_words_do_not_beat_the_meaning() -> None:
    german = [
        "Die Ruhepause dauert 45 Minuten",
        *(f"Regel {i} in Absatz a) gilt" for i in range(9)),
    ]
    words = Keywords(german).ranking("How long is a break in a nine hour shift, rule a)?")
    assert best_first(rrf(range(10), words))[0] == 0
    # a code is worth more than being close in meaning
    rows = [f"employee FINEMP10{i}: works in sales" for i in range(10, 60)]
    words = Keywords(rows).ranking("When did employee FINEMP1052 join the company?")
    assert best_first(rrf(range(50), words))[0] == 42


def test_rows_that_match_only_a_part_of_another_rows_match_are_left_out() -> None:
    rows = [
        "full name: Aadhya Patel; role: Sales Manager; city: Pune; salary: 10",
        "full name: Aadhya Singh; role: Sales Manager; city: Pune; salary: 20",
        "full name: Ishaan Patel; role: Engineer; city: Delhi; salary: 30",
        "full name: Diya Nair; role: Engineer; city: Pune; salary: 40",
    ]
    assert outdone("What is the salary of Aadhya Patel?", rows) == {1, 2, 3}
    assert outdone("Wie hoch ist das Gehalt von Aadhya Patel?", rows) == {1, 2, 3}
    # Two people: both rows stay, the look-alikes go.
    assert outdone("Who earns more, Aadhya Patel or Diya Nair?", rows) == {1, 2}
    # A filter: every row that fits stays.
    assert outdone("Which sales managers work in Pune?", rows) == {2, 3}
    # A misspelled name or no word in common: nothing is thrown away blindly.
    assert outdone("What does Adhya Patel earn?", rows) == {1, 3}
    assert outdone("كم راتبه؟", rows) == set()


def test_only_whole_table_rows_are_marked_as_rows() -> None:
    table = read_document(b"name,note\nAnna,short\nBert," + b"long words " * 60, "people.csv")
    pieces = cut(table, Recipe("records", 400))
    assert pieces[0].row
    assert len(pieces) > 2 and not any(p.row for p in pieces[1:])  # Bert's row had to be split
    assert not any(p.row for p in cut(read_document(b"# A\n\ntext " * 40, "a.md"), FIXED))
