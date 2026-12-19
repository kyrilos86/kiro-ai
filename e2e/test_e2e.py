"""Browser end-to-end test (Playwright). Starts the real server on a temp DB in demo mode, drives the real UI."""
import os, subprocess, sys, tempfile, time, pathlib
import httpx
import pytest
from playwright.sync_api import sync_playwright, expect

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = int(os.getenv("E2E_PORT", "8765"))
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = pathlib.Path(os.getenv("E2E_SHOTS", ROOT / "docs" / "screenshots"))
VIDEO_DIR = os.getenv("E2E_VIDEO_DIR")


@pytest.fixture(scope="module")
def server():
    tmp = tempfile.mkdtemp(prefix="kiro-e2e-")
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{tmp}/e2e.db", "ENABLE_DEMO": "true",
           "SECRET_KEY": "e2e-secret-key-0123456789-abcdefghijklmnop", "ANTHROPIC_API_KEY": "",
           "SLACK_SIGNING_SECRET": "", "SLACK_BOT_TOKEN": ""}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "kiro.main:app", "--port", str(PORT)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            if httpx.get(BASE + "/healthz").status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.25)
    else:
        proc.kill(); raise RuntimeError("server did not start")
    yield
    proc.terminate(); proc.wait(5)


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(slow_mo=int(os.getenv("E2E_SLOWMO", "0")))
        yield b
        b.close()


def shot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.wait_for_timeout(250)
    page.screenshot(path=str(SHOTS / f"{name}.png"))


def new_page(browser, **kw):
    ctx_args = dict(viewport={"width": 1366, "height": 800}, device_scale_factor=2, **kw)
    if VIDEO_DIR:
        ctx_args.update(record_video_dir=VIDEO_DIR, record_video_size={"width": 1366, "height": 800})
    ctx = browser.new_context(**ctx_args)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "fonts.g" not in m.text and "ERR_" not in m.text and "Failed to load resource" not in m.text else None)
    return ctx, page, errors


def test_full_user_journey(server, browser):
    ctx, page, errors = new_page(browser)
    page.goto(BASE)

    # --- sign-in screen
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    expect(page.get_by_text("Try demo as Member")).to_be_visible()
    shot(page, "01-login")

    # wrong password shows an error and stays signed out
    page.fill("#loginEmail", "sam@kiro.demo"); page.fill("#loginPassword", "wrong-password")
    page.click("#loginBtn")
    expect(page.locator("#authError")).to_contain_text("Invalid email or password")

    # --- demo member
    page.click("text=Try demo as Member")
    expect(page.locator("#userName")).to_have_text("Sam (Member)")
    expect(page.locator("#adminNav")).to_be_hidden()
    expect(page.locator("#openTasks")).to_have_text("3")
    shot(page, "02-overview")

    # member must not see the restricted channel
    options = page.locator("#chatChannel option").all_inner_texts()
    assert "#eng-ops" in options and "#support-leads" not in options

    # --- AI assistant: answers from #eng-ops memory, then proves isolation in #support
    page.click(".nav[data-page=assistant]")
    page.select_option("#chatChannel", label="#eng-ops")
    page.fill("#chatInput", "When is the launch review?"); page.click("#chatSend")
    last = page.locator(".bubble.bot").last
    expect(last).to_contain_text("Friday at 10 AM")
    expect(last).to_contain_text("DEMO MODE")
    shot(page, "03-assistant-eng-ops")
    page.select_option("#chatChannel", label="#support")
    page.fill("#chatInput", "When is the launch review?"); page.click("#chatSend")
    expect(page.locator(".bubble.bot").last).not_to_contain_text("Friday")
    shot(page, "04-assistant-isolation")

    # --- memory
    page.click(".nav[data-page=memory]")
    page.select_option("#memChannel", label="#launch")
    page.fill("#memoryFact", "Press embargo lifts at 9 AM on launch day.")
    page.click("#memoryForm button")
    expect(page.locator("#memoryList")).to_contain_text("Press embargo lifts")
    shot(page, "05-memory")

    # --- tasks: create, change status, delete
    page.click(".nav[data-page=tasks]")
    page.select_option("#taskChannel", label="#launch")
    page.fill("#taskTitle", "Book the launch webinar"); page.fill("#taskOwner", "Priya")
    page.click("#taskForm button")
    row = page.locator(".task-row", has_text="Book the launch webinar")
    expect(row).to_be_visible()
    row.locator("select").select_option("Done")
    expect(page.locator(".task-row", has_text="Book the launch webinar").locator("select")).to_have_value("Done")
    shot(page, "06-tasks")
    page.once("dialog", lambda d: d.accept())
    page.locator(".task-row", has_text="Book the launch webinar").locator(".delete").click()
    expect(page.locator(".task-row", has_text="Book the launch webinar")).to_have_count(0)

    # --- weekly report
    page.click(".nav[data-page=reports]")
    page.select_option("#reportChannel", label="#eng-ops")
    page.click("#makeReport")
    expect(page.locator("#reportOutput")).to_contain_text("Recent topics in #eng-ops")
    shot(page, "07-report")

    # --- sign out, then the admin experience
    page.click(".signout")
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
    page.click("text=Try demo as Admin")
    expect(page.locator("#userName")).to_have_text("Alex (Admin)")
    assert "#support-leads" in page.locator("#chatChannel option").all_inner_texts()
    page.click(".nav[data-page=admin]")
    page.fill("#newChannel", "#roadmap"); page.click("#channelForm button")
    expect(page.locator("#adminChannels")).to_contain_text("#roadmap")
    page.locator('[data-slack-input]').first.fill("C0ABCDEF123")
    page.locator('[data-action="save-slack"]').first.click()
    expect(page.locator("#toast")).to_contain_text("Slack channel linked")
    page.locator('[data-action="members"]').nth(1).click()
    expect(page.locator("#membersTitle")).to_contain_text("Members of")
    shot(page, "08-admin")

    assert errors == [], errors
    ctx.close()


def test_member_forbidden_api_from_browser_session(server, browser):
    """Even if a member crafts requests by hand, the server refuses admin routes."""
    ctx, page, _ = new_page(browser)
    page.goto(BASE); page.click("text=Try demo as Member")
    expect(page.locator("#userName")).to_have_text("Sam (Member)")
    status = page.evaluate("fetch('/api/users').then(r => r.status)")
    assert status == 403
    ids = page.evaluate("fetch('/api/channels').then(r => r.json())")
    assert all(c["name"] != "#support-leads" for c in ids)
    ctx.close()


def test_mobile_layout_has_no_horizontal_scroll(server, browser):
    ctx, page, _ = new_page(browser)
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(BASE); page.click("text=Try demo as Member")
    expect(page.locator("#userName")).to_have_text("Sam (Member)")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    page.click(".nav[data-page=tasks]")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    shot(page, "09-mobile-tasks")
    ctx.close()
