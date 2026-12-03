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


def bottom_bar(page):
    """The bottom bar's (link, label) pairs, and the label marked as the current page."""
    nav = re.search(r'<nav class="bottom-nav" aria-label="Main">.*?</nav>', page, re.S).group(0)
    links = re.findall(r'<a href="([^"]+)"[^>]*>.*?<span>([^<]+)</span>', nav, re.S)
    current = re.findall(r'aria-current="page">.*?<span>([^<]+)</span>', nav, re.S)
    return links, current


def test_phones_get_a_bottom_bar_instead_of_a_menu_button(owner):
    """The owner's request (PR #10): three tabs at the bottom; Settings is behind Profile."""
    client, _ = owner
    page = text(client.get("/meetings"))
    assert "data-menu-button" not in page and 'aria-label="Menu"' not in page
    links, current = bottom_bar(page)
    assert links == [("/meetings", "Meetings"), ("/actions", "Action Items"), ("/settings", "Profile")]
    assert current == ["Meetings"]
    for url, here in (("/actions", "Action Items"), ("/settings/ai", "Profile"), ("/lab", "Profile")):
        assert bottom_bar(text(client.get(url)))[1] == [here], url


def test_the_bottom_bar_shows_the_open_action_count(app, demo):
    client, _ = demo
    page = text(client.get("/meetings"))
    sidebar_count = re.search(r'<span class="count" title="Open action items">(\d+)</span>', page).group(1)
    assert f'<b class="bottom-count" title="Open action items">{sidebar_count}</b>' in page


def test_the_bottom_bar_is_for_phones_only_and_never_hides_the_page():
    assert re.search(r"@media \(min-width: 56rem\) \{[^@]*\.bottom-nav \{ display: none; \}", CSS)
    assert re.search(r"^\.sidebar-menu \{ display: none; \}", CSS, re.M)  # no menu under 56rem, JavaScript or not
    phone = re.search(r"@media \(max-width: 55\.99rem\) \{\n(.*?)\n\}", CSS, re.S).group(1)
    assert "padding-bottom: calc(var(--bottom-nav)" in phone  # the end of a page clears the bar
    assert "@media (max-width: 55.99rem) { .toasts { bottom: calc(var(--bottom-nav)" in CSS  # toasts sit above it
    assert "env(safe-area-inset-bottom)" in CSS  # above the iPhone's home bar
    base = (Path(__file__).parent.parent / "stickyminutes" / "templates" / "base.html").read_text(encoding="utf-8")
    assert "viewport-fit=cover" in base


def test_the_settings_buttons_keep_one_shape_whatever_the_page():
    """The owner's report (PR #11): on AI & Models, Appearance dropped to its own line, because that longer page
    has a scrollbar that made the row 15px narrower. Now the scrollbar's room is always kept, and under 48rem the
    four buttons are a 2 x 2 grid or (from 36rem) one row of four, never "three and one"."""
    assert re.search(r"^html \{[^}]*scrollbar-gutter: stable;", CSS, re.M)
    phone = re.search(r"@media \(max-width: 47\.99rem\) \{\n  \.settings-nav ul \{ display: grid; grid-template-columns: repeat\(2, minmax\(0, 1fr\)\); \}", CSS)
    row = re.search(r"@media \(min-width: 36rem\) and \(max-width: 47\.99rem\) \{\n  \.settings-nav ul \{ grid-template-columns: repeat\(4, auto\);", CSS)
    assert phone and row
