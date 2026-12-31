"""Page roles, read by the local chat model while a document is indexed.

Whether a page is a cover, a section opener, a table of contents or content is not something a
rule can tell for every document, so the model reads the pages in small groups and says. The
result is stored with every chunk (role, section number and title), which lets a question about
"the second section" be answered from the labels instead of counting headings in running text.
The local model is used, so no document text leaves the machine.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.rag.parse import Page

log = logging.getLogger(__name__)

ROLES = ("cover", "section", "contents", "content")
BATCH_PAGES = 6  # pages per model call: short prompts keep a small model on task
HEAD_CHARS = 300  # how much of a page's start the model sees

PROMPT = (
    "You classify the pages of a document. For every page you get its number, how many "
    "characters it holds and how its text starts (a line tagged [size N] was set in a different "
    "size than the body text). Give each page one role:\n"
    "cover: the title page of the whole document.\n"
    "section: a page that opens a module or section. It names the section and has little other "
    "text.\n"
    "contents: a table of contents, an index or a list of the sections.\n"
    "content: everything else: running text, examples, lists, exercises.\n"
    "A page that only holds a short title, with or without a size tag, opens a section. For a "
    "section page write the section's title with all its words exactly as the page shows it, "
    "otherwise leave the title empty. Reply with one line per page and nothing else, in the "
    "form: p<number> | <role> | <title>\n\n"
    "Example pages:\n"
    "p1 (30 chars): [size 40] Cooking Basics\n"
    "p2 (410 chars): Welcome to this guide. You will learn ...\n"
    "p3 (260 chars): Contents / Soups / Salads\n"
    "p4 (12 chars): [size 30] Soups\n"
    "p5 (390 chars): [size 50] 1 / Tomato soup: boil tomatoes ...\n"
    "p6 (14 chars): Salads and Dips\n"
    "p7 (380 chars): 2 / Caesar salad: toss romaine ...\n"
    "Example reply:\n"
    "p1 | cover | Cooking Basics\n"
    "p2 | content |\n"
    "p3 | contents |\n"
    "p4 | section | Soups\n"
    "p5 | content |\n"
    "p6 | section | Salads and Dips\n"
    "p7 | content |"
)


@dataclass(frozen=True)
class PageRole:
    role: str
    title: str = ""


def _head(page: Page) -> str:
    return (
        f"p{page.number} ({len(page.text)} chars): "
        + " / ".join(page.text.split("\n"))[:HEAD_CHARS]
    )


def parse_roles(reply: str, wanted: set[int]) -> dict[int, PageRole]:
    """One `p<number> | <role> | <title>` line per page. Lines it cannot read are skipped."""
    out: dict[int, PageRole] = {}
    for line in reply.splitlines():
        m = re.match(r"\s*p(\d+)\s*\|\s*(\w+)\s*\|?\s*(.*)", line, re.I)
        if m and int(m[1]) in wanted:
            role = m[2].lower()
            out[int(m[1])] = PageRole(role if role in ROLES else "content", m[3].strip())
    return out


async def analyze_pages(model: BaseChatModel, pages: list[Page]) -> dict[int, PageRole]:
    """The role of every page. A group the model cannot answer is left out (its pages are plain
    content), so a bad reply costs structure, never the document. When the model server cannot be
    reached at all the rest is skipped: every further group would only wait for the same error."""
    roles: dict[int, PageRole] = {}
    for i in range(0, len(pages), BATCH_PAGES):
        group = pages[i : i + BATCH_PAGES]
        try:
            reply = await model.ainvoke(
                [SystemMessage(PROMPT), HumanMessage("\n".join(_head(p) for p in group))]
            )
        except (httpx.ConnectError, httpx.ConnectTimeout, ConnectionError):
            log.warning("page structure skipped: the platform's local model is not reachable")
            break
        except Exception:
            log.exception("page structure could not be read")
            continue
        text: Any = reply.text  # a string that older versions offer as a method
        text = text if isinstance(text, str) else str(text())
        roles |= parse_roles(text, {p.number for p in group})
    return roles


def structure_metadata(pages: list[Page], roles: dict[int, PageRole]) -> dict[int, dict[str, Any]]:
    """Per page: its role, the section it belongs to and how many sections the document has."""
    total = sum(1 for r in roles.values() if r.role == "section")
    meta: dict[int, dict[str, Any]] = {}
    number, title = 0, ""
    for p in pages:
        r = roles.get(p.number, PageRole("content"))
        if r.role == "section":
            number += 1
            title = r.title or p.text.split("\n")[0]
        meta[p.number] = {
            "role": r.role,
            "section_no": number,
            "section": title,
            "sections_total": total,
        }
    return meta
