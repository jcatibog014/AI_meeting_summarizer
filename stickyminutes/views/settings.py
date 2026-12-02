"""Settings: your account, the workspace (name, time zone), which Claude model and prompt, and the look.

Settings holds every control and preference (the theme, Log out); the menus
only take you to pages. It is several small pages with a menu of their own
(`SECTIONS`, the owner's request): /settings is Profile, /settings/<section> the others.
Later stages add forms through `actions` (and say which page they belong to in
`ACTION_SECTION`) and data through `extras`.
"""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from .. import budget, db, llm, pricing, summarize
from ..auth import login_required, name_problem, not_for_demo, password_problem, set_password
from ..dates import is_zone, utcnow, zone_names

bp = Blueprint("settings", __name__)
# The pages of Settings, in menu order: (slug, title, icon). The first is /settings.
SECTIONS = (("profile", "Profile", "user"), ("workspace", "Workspace", "building"),
            ("ai", "AI & Models", "sparkle"), ("appearance", "Appearance", "sun"))
SECTION_TITLES = dict((slug, title) for slug, title, _ in SECTIONS)
# Forms that later modules add: action name -> function(s, workspace, form) -> (errors, message)
actions = {}
# Which page each form is on, so a save comes back to it.
ACTION_SECTION = {"name": "profile", "password": "profile"}
# Extra things the page shows: function(s, workspace) -> dict
extras = []


def zone_choices():
    """Every time zone, as "Asia/Manila", sorted (the ones with a "/" are the real places)."""
    return sorted(name for name in zone_names() if "/" in name and not name.startswith(("Etc/", "SystemV/")))


def save_workspace(s, workspace, form):
    errors = {}
    name = " ".join(form.get("name", "").split())
    zone_name = form.get("time_zone", "").strip()
    if problem := name_problem(name, "a name for the workspace"):
        errors["name"] = problem
    if not is_zone(zone_name):
        errors["time_zone"] = "Choose a time zone from the list."
    if errors:
        return errors, None
    workspace.name, workspace.time_zone = name, zone_name
    return {}, "The workspace is saved."


def save_model(s, workspace, form):
    choice = form.get("model", "")
    if choice not in pricing.MODELS:
        return {"model": "Choose a model from the list."}, None
    workspace.model = choice
    return {}, f"New summaries will use {pricing.MODELS[choice].label}."


def save_prompt(s, workspace, form):
    choice = form.get("prompt_version", "")
    if choice not in summarize.prompt_versions():
        return {"prompt_version": "Choose a prompt from the list."}, None
    workspace.prompt_version = choice
    return {}, f"New summaries will use prompt {choice}."


def save_ai(s, workspace, form):
    """The AI & Models page saves the model and the prompt with one button."""
    errors, model_message = save_model(s, workspace, form)
    prompt_errors, _ = save_prompt(s, workspace, form)
    errors.update(prompt_errors)
    if errors:
        return errors, None
    return {}, f"New summaries will use {pricing.MODELS[workspace.model].label} and prompt {workspace.prompt_version}."


actions["workspace"] = save_workspace
actions["ai"] = save_ai
actions["model"] = save_model    # one choice at a time still works (the tests and older forms use it)
actions["prompt"] = save_prompt
ACTION_SECTION.update(workspace="workspace", ai="ai", model="ai", prompt="ai")


def section_url(section):
    """/settings for the first page, /settings/<slug> for the others."""
    return url_for("settings.page", section=None if section == SECTIONS[0][0] else section)


@bp.route("/settings", methods=["GET", "POST"], defaults={"section": None})
@bp.route("/settings/<section>", methods=["GET", "POST"])
@login_required
def page(section):
    if section == SECTIONS[0][0]:
        return redirect(section_url(section))  # one address per page
    section = section or SECTIONS[0][0]
    if section not in SECTION_TITLES:
        abort(404)
    s = db.session()
    errors = {}
    if request.method == "POST":
        action = request.form.get("action")
        section = ACTION_SECTION.get(action, section)  # its errors show on its own page
        if action == "name":
            not_for_demo("The demo can't change its account.")
            name = " ".join(request.form.get("user_name", "").split())
            if problem := name_problem(name):
                errors["user_name"] = problem
            else:
                g.user.name = name
                s.commit()
                flash("Your name has been changed.")
                return redirect(section_url(section))
        elif action == "password":
            not_for_demo("The demo can't change its account.")
            if not check_password_hash(g.user.password_hash, request.form.get("current_password", "")):
                errors["current_password"] = "That isn't your current password."
            new = request.form.get("new_password", "")
            if problem := password_problem(new, request.form.get("confirm_password", "")):
                errors["new_password"] = problem
            if not errors:
                set_password(g.user, new)
                s.commit()
                session["session_version"] = g.user.session_version  # this device stays logged in
                flash("Your password has been changed. Your other devices are logged out.")
                return redirect(section_url(section))
        elif action in actions:
            errors, message = actions[action](s, g.workspace, request.form)
            if not errors:
                s.commit()
                flash(message)
                return redirect(section_url(section))
            s.rollback()
        else:
            abort(400, "Choose something to change.")
    data = {}
    for extra in extras:
        data.update(extra(s, g.workspace))
    app = current_app._get_current_object()
    data.update(practice=llm.is_practice(app), spent_today=budget.spent_today(s, utcnow()),
                cap_micros=budget.cap_micros(app))
    return render_template("settings.html", errors=errors, form=request.form, zones=zone_choices(),
                           models=pricing.MODELS.values(), versions=summarize.prompt_versions(),
                           section=section, section_title=SECTION_TITLES[section], sections=SECTIONS,
                           section_url=section_url, **data), 400 if errors else 200
