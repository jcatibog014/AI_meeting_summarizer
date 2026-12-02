"""Review & Proof: accepting, rejecting and editing notes, and the proof shown with them."""
import re

from sqlalchemy import select

from stickyminutes import db
from stickyminutes.llm import FakeClaude
from stickyminutes.models import Item, Meeting

from .conftest import post, text, words
from .samples import GOOD
from .test_summarize import add_meeting, run_summary, use_claude


def summarized(app, client):
    use_claude(app, GOOD)
    meeting_id = add_meeting(client)
    run_summary(client, meeting_id)
    return meeting_id


def item_of(app, meeting_id, kind, position=0):
    with app.app_context():
        s = db.session()
        item = s.scalar(select(Item).where(Item.meeting_id == meeting_id, Item.kind == kind, Item.position == position))
        s.expunge(item)
        return item


def test_the_notes_show_their_proof_and_buttons(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    page = words(client.get(f"/meetings/{meeting_id}"))
    assert "0 of 6 notes checked" in page
    assert "Proof" in page and "“We agreed last week on 450 pesos, so let's keep it.” line 4" in page
    assert page.count("Accept") >= 6 and "Reject" in page
    assert text(client.get(f"/meetings/{meeting_id}")).count('aria-label="Edit"') == 6


def test_accept_is_the_green_button_and_reject_an_outline(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    page = text(client.get(f"/meetings/{meeting_id}"))
    assert page.count('class="note-button note-accept"') == 6
    assert page.count('class="note-button note-reject"') == 6


def test_run_again_is_an_outline_button_unless_it_is_free(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)  # as if with an API key: running again costs money
    page = text(client.get(f"/meetings/{meeting_id}"))
    assert re.search(r'class="button button-block button-quiet" type="submit">.*?Run again', page, re.S)
    app.extensions["claude"] = FakeClaude()  # practice mode: free, so it may stay solid
    page = text(client.get(f"/meetings/{meeting_id}"))
    assert re.search(r'class="button button-block" type="submit">.*?Run again', page, re.S)


def test_accept_reject_and_undo(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    decision = item_of(app, meeting_id, "decision")
    response = post(client, f"/items/{decision.id}/review", {"decision": "accept"})
    assert response.status_code == 302 and response.headers["Location"].endswith(f"#item-{decision.id}")
    assert item_of(app, meeting_id, "decision").review == "accepted"
    post(client, f"/items/{decision.id}/review", {"decision": "reject"})
    assert item_of(app, meeting_id, "decision").review == "rejected"
    page = words(client.get(f"/meetings/{meeting_id}"))
    assert "1 of 6 notes checked" in page and "Rejected" in page
    post(client, f"/items/{decision.id}/review", {"decision": "undo"})
    assert item_of(app, meeting_id, "decision").review == "unreviewed"
    assert post(client, f"/items/{decision.id}/review", {"decision": "maybe"}).status_code == 400


def test_edit_an_action_item(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    action = item_of(app, meeting_id, "action")
    page = text(client.get(f"/items/{action.id}/edit"))
    assert "Edit Action Item" in page and "Said: “by Friday”" in page
    assert "Line 2, Ben Cruz:" in page  # the proof beside the form
    response = post(client, f"/items/{action.id}/edit", {"text": "Send the label files to the printer",
                                                         "owner": "Ana Reyes", "due_date": "2026-12-01", "priority": "low"})
    assert response.status_code == 302
    edited = item_of(app, meeting_id, "action")
    assert (edited.owner, edited.due_date.isoformat(), edited.priority) == ("Ana Reyes", "2026-12-01", "low")
    assert edited.edited and edited.review == "accepted" and edited.due_phrase is None
    assert "Edited" in words(client.get(f"/meetings/{meeting_id}"))


def test_edit_a_decisions_reason(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    decision = item_of(app, meeting_id, "decision", 1)
    post(client, f"/items/{decision.id}/edit", {"text": "Launch on December 15", "detail": "The roaster delivers on the 10th"})
    assert item_of(app, meeting_id, "decision", 1).detail == "The roaster delivers on the 10th"


def test_edit_problems_come_back_on_the_form(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    action = item_of(app, meeting_id, "action")
    response = post(client, f"/items/{action.id}/edit", {"text": " ", "owner": "Nobody", "due_date": "soon", "priority": "urgent"})
    assert response.status_code == 400
    page = text(response)
    for message in ("Write the note.", "Choose someone from the list.", "Enter a date like", "Choose a priority."):
        assert message in page


def test_another_workspace_cant_touch_the_notes(app, owner, demo):
    client, _ = owner
    meeting_id = summarized(app, client)
    action = item_of(app, meeting_id, "action")
    stranger, _ = demo
    assert stranger.get(f"/items/{action.id}/edit").status_code == 404
    assert post(stranger, f"/items/{action.id}/review", {"decision": "reject"}).status_code == 404
    assert post(stranger, f"/items/{action.id}/edit", {"text": "Mine"}).status_code == 404


# ---------- Finish review (PR #5) ----------

def check_every_note(app, client, meeting_id, decision="accept"):
    with app.app_context():
        ids = db.session().scalars(select(Item.id).where(Item.meeting_id == meeting_id)).all()
    for item_id in ids:
        post(client, f"/items/{item_id}/review", {"decision": decision})


def test_finish_review_waits_for_every_note(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    page = words(client.get(f"/meetings/{meeting_id}"))
    assert "Finish the Review 6 notes left to check." in page
    assert 'disabled' in text(client.get(f"/meetings/{meeting_id}")).split('id="finish-review"')[1].split("</section>")[0]
    response = post(client, f"/meetings/{meeting_id}/finish-review")
    assert "Check the 6 notes left first" in words(client.get(response.headers["Location"]))
    with app.app_context():
        assert db.session().get(Meeting, meeting_id).reviewed_at is None


def test_finish_review_opens_the_finished_summary_and_leaves_actions_open(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    check_every_note(app, client, meeting_id)
    decision = item_of(app, meeting_id, "decision")
    post(client, f"/items/{decision.id}/review", {"decision": "reject"})  # a rejected note counts as checked
    assert "Every Note Is Checked" in words(client.get(f"/meetings/{meeting_id}"))
    response = post(client, f"/meetings/{meeting_id}/finish-review")
    assert response.headers["Location"].endswith(f"/meetings/{meeting_id}/summary")
    page = words(client.get(response.headers["Location"]))
    assert "Finished Summary" in page and "Reviewed" in page and "The review is finished." in page
    assert "The launch is on December 15." in page and "The price stays at 450 pesos." not in page  # rejected: left out
    assert "Export & Share" in page and "Go to Action Items" in page
    # The action items are still open: finishing a review isn't finishing the work.
    with app.app_context():
        statuses = db.session().scalars(select(Item.status).where(Item.meeting_id == meeting_id, Item.kind == "action")).all()
        assert statuses == ["open", "open"]
    assert "Open 2" in words(client.get("/actions"))
    # The meeting says Reviewed, on its page and on the board.
    assert "Review Finished" in words(client.get(f"/meetings/{meeting_id}"))
    assert "Reviewed" in words(client.get("/meetings"))


def test_undoing_a_note_or_running_again_reopens_the_review(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    check_every_note(app, client, meeting_id)
    post(client, f"/meetings/{meeting_id}/finish-review")
    point = item_of(app, meeting_id, "point")
    post(client, f"/items/{point.id}/review", {"decision": "undo"})
    with app.app_context():
        assert db.session().get(Meeting, meeting_id).reviewed_at is None
    check_every_note(app, client, meeting_id)
    post(client, f"/meetings/{meeting_id}/finish-review")
    post(client, f"/meetings/{meeting_id}/summarize")
    with app.app_context():
        assert db.session().get(Meeting, meeting_id).reviewed_at is None


def test_the_finished_summary_is_always_one_click_away(app, owner):
    client, _ = owner
    meeting_id = summarized(app, client)
    assert f'href="/meetings/{meeting_id}/summary"' in text(client.get(f"/meetings/{meeting_id}"))
    page = words(client.get(f"/meetings/{meeting_id}/summary"))
    assert "Not reviewed yet 6 notes left to check" in page


def test_another_workspace_cant_finish_or_read_it(app, owner, demo):
    client, _ = owner
    meeting_id = summarized(app, client)
    stranger, _ = demo
    assert post(stranger, f"/meetings/{meeting_id}/finish-review").status_code == 404
    assert stranger.get(f"/meetings/{meeting_id}/summary").status_code == 404
