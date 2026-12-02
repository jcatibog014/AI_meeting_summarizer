"""The phone view (the owner's request, PR #8): jump links on the long meeting page, wide tables that
stack into cards, and the CSS rules that keep every page inside a phone's width."""
import re
from pathlib import Path

from sqlalchemy import select

from stickyminutes import db
from stickyminutes.models import EvalRun

from .conftest import text
from .test_demo import demo_meetings

CSS = (Path(__file__).parent.parent / "stickyminutes" / "static" / "style.css").read_text(encoding="utf-8")


def test_the_notes_have_jump_links_to_each_column_and_the_transcript(app, demo):
    client, workspace_id = demo
    meeting = demo_meetings(app, workspace_id)[0]
    page = text(client.get(f"/meetings/{meeting.id}"))
    jump = re.search(r'<nav class="board-jump" aria-label="Jump to">.*?</nav>', page, re.S).group(0)
    targets = re.findall(r'href="#([^"]+)"', jump)
    assert len(targets) == 5 and targets[-1] == "transcript"
    for target in targets:
        assert f'id="{target}"' in page, target
    labels = [" ".join(re.sub(r"<[^>]+>", " ", a).split()) for a in re.findall(r"<a [^>]*>(.*?)</a>", jump, re.S)]
    assert labels[0].startswith("Key Points ") and labels[-1] == "Transcript"


def test_wide_tables_label_every_cell_so_they_can_stack_on_phones(app, demo):
    client, workspace_id = demo
    with app.app_context():
        test_run = db.session().scalar(select(EvalRun).where(EvalRun.workspace_id == workspace_id))
    for url in ("/lab", "/lab/tests", "/lab/problems", f"/lab/tests/{test_run.id}"):
        page = text(client.get(url))
        tables = re.findall(r"<table class=\"([^\"]+)\">(.*?)</table>", page, re.S)
        assert tables, url
        for classes, table in tables:
            assert "table-stack" in classes, url
            headings = [" ".join(h.split()).lower() for h in re.findall(r"<th[^>]*>([^<]*)</th>", table.split("</thead>")[0])]
            for cell in re.findall(r"<t[dh](?![a-z])[^>]*>", table.split("</thead>")[-1]):
                if "stack-title" in cell or "colspan" in cell:
                    continue
                label = re.search(r'data-label="([^"]+)"', cell)
                assert label, (url, cell)
                assert label.group(1).lower() in headings, (url, label.group(1))


def test_forms_and_long_titles_fit_a_phone():
    # A grid's one column may never grow past its box (a date box once made New Meeting 400px wide).
    assert re.search(r"^\.stack \{[^}]*grid-template-columns: minmax\(0, 1fr\)", CSS, re.M)
    assert re.search(r"^\.field \{[^}]*grid-template-columns: minmax\(0, 1fr\)", CSS, re.M)
    phone = CSS.split("/* ---------- Phones")[1]
    assert ".page-head { flex-wrap: wrap;" in phone
    assert ".board-jump { display: block;" in phone
