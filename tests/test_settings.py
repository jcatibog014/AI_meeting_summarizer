"""Settings: its pages (Profile, Workspace, AI & Models, Appearance), and what the demo can't change."""
import re

from stickyminutes import db
from stickyminutes.models import Workspace

from .conftest import PASSWORD, is_logged_in, post, text, words

PAGES = {
    "/settings": ("Your Account", "Log Out"),
    "/settings/workspace": ("Workspace", "Time zone"),
    "/settings/ai": ("Claude Model", "Prompt", "Save model preferences"),
    "/settings/appearance": ("Appearance", "Theme"),
}


def test_settings_is_four_pages_with_a_menu(owner):
    client, _ = owner
    for url, headings in PAGES.items():
        response = client.get(url)
        assert response.status_code == 200, url
        page = words(response)
        for heading in headings:
            assert heading in page, (url, heading)
        menu = re.search(r'<nav class="settings-nav".*?</nav>', text(response), re.S).group(0)
        assert re.findall(r"<span>([^<]+)</span>", menu) == ["Profile", "Workspace", "AI & Models", "Appearance"]
        assert re.findall(r'href="([^"]+)" aria-current="page"', menu) == [url]
    # Each page shows only its own part.
    assert "Claude Model" not in words(client.get("/settings"))
    assert "Your Account" not in words(client.get("/settings/ai"))


def test_profile_has_one_address_and_unknown_pages_are_404(owner):
    client, _ = owner
    response = client.get("/settings/profile")
    assert response.status_code == 302 and response.headers["Location"].endswith("/settings")
    assert client.get("/settings/billing").status_code == 404


def test_change_the_workspace_and_model(app, owner):
    client, workspace_id = owner
    response = post(client, "/settings/workspace", {"action": "workspace", "name": "Team Meetings", "time_zone": "Asia/Tokyo"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/settings/workspace")
    response = post(client, "/settings/ai", {"action": "ai", "model": "claude-sonnet-5-5", "prompt_version": "v2"})
    assert response.status_code == 302 and response.headers["Location"].endswith("/settings/ai")
    with app.app_context():
        workspace = db.session().get(Workspace, workspace_id)
        assert (workspace.name, workspace.time_zone, workspace.model, workspace.prompt_version) == \
            ("Team Meetings", "Asia/Tokyo", "claude-sonnet-5-5", "v2")


def test_a_made_up_model_or_zone_is_refused_on_its_own_page(owner):
    client, _ = owner
    response = post(client, "/settings", {"action": "ai", "model": "gpt-9", "prompt_version": "v1"})
    assert response.status_code == 400 and "Choose a model from the list" in text(response)
    assert "Claude Model" in words(response)  # the AI & Models page, where the mistake is
    response = post(client, "/settings", {"action": "workspace", "name": "X", "time_zone": "Mars/Base"})
    assert response.status_code == 400 and "Choose a time zone" in text(response)


def test_the_save_buttons_sit_under_the_fields(owner):
    client, _ = owner
    for url in ("/settings", "/settings/workspace", "/settings/ai"):
        page = text(client.get(url))
        assert '<div class="form-actions start">' in page, url
        assert '<div class="form-actions">' not in page, url


def test_practice_mode_says_so_in_one_short_line(owner):
    client, _ = owner
    page = words(client.get("/settings/ai"))
    assert "Practice mode is on. Add ANTHROPIC_API_KEY on the server to use Claude." in page


def test_changing_the_password_keeps_this_device_logged_in(owner):
    client, _ = owner
    response = post(client, "/settings", {"action": "password", "current_password": PASSWORD,
                                          "new_password": "new password 1", "confirm_password": "new password 1"})
    assert response.status_code == 302
    assert is_logged_in(client)


def test_the_demo_cant_change_its_account(demo):
    client, _ = demo
    assert post(client, "/settings", {"action": "name", "user_name": "Hacker"}).status_code == 403
    for url in PAGES:
        assert "You are in demo mode. Account settings are locked." in words(client.get(url)), url
    profile = words(client.get("/settings"))
    assert "Lea Ramos" in profile and "Leave the demo" in profile and "Your name" not in profile
