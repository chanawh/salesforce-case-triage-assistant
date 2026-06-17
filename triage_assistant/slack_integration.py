"""
Slack-side automation: opening the Slackbot tab, handling workspace
sign-in/SSO if Slack isn't already authenticated, finding and filling the
message composer, and creating a paste-ready code snippet containing the
generated triage prompt.

send_case_details_to_slackbot() is the single entry point main.py calls:
it builds the prompt (via prompt_builder), opens Slack, and pastes the
result in.
"""
import time

from . import browser
from . import config
from . import prompt_builder


def open_slackbot_tab(browser_page):
    print("\nOpening Slackbot in a different tab in the same browser...")
    try:
        slack_tab = browser_page.new_tab(config.SLACKBOT_URL)
        time.sleep(5)
        return slack_tab
    except Exception as e:
        print(f"new_tab failed: {e}")
        print("Fallback: opening Slackbot in the same tab.")
        browser_page.get(config.SLACKBOT_URL)
        time.sleep(5)
        return browser_page

def slack_body_text(slack_tab):
    try:
        return browser.clean_text(
            slack_tab.run_js("return document.body ? document.body.innerText : '';") or ""
        )
    except Exception:
        return ""

def is_slack_workspace_signin_page(slack_tab):
    try:
        url = slack_tab.url.lower()
    except Exception:
        url = ""
    body = slack_body_text(slack_tab)
    return (
        "workspace-signin" in url
        or "Sign in to your workspace" in body
        or "Enter your workspace" in body
        or "your-workspace.slack.com" in body
    )

def enter_slack_workspace_and_continue(slack_tab, workspace_url):
    print(f"Entering Slack workspace URL: {workspace_url}")
    js = r"""
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (
            style.display === "none" ||
            style.visibility === "hidden" ||
            style.opacity === "0"
        ) {
            return false;
        }
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    const workspaceUrl = arguments[0];
    const inputs = Array.from(document.querySelectorAll("input"))
        .filter(visible);
    let input = null;
    for (const el of inputs) {
        const placeholder = el.getAttribute("placeholder") || "";
        const aria = el.getAttribute("aria-label") || "";
        const name = el.getAttribute("name") || "";
        const id = el.getAttribute("id") || "";
        const combined = `${placeholder} ${aria} ${name} ${id}`.toLowerCase();
        if (
            combined.includes("workspace") ||
            combined.includes("slack") ||
            combined.includes("domain") ||
            combined.includes("team")
        ) {
            input = el;
            break;
        }
    }
    if (!input && inputs.length > 0) {
        input = inputs[0];
    }
    if (!input) {
        return {
            ok: false,
            reason: "workspace input not found"
        };
    }
    input.focus();
    input.value = workspaceUrl;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    const buttons = Array.from(document.querySelectorAll("button"))
        .filter(visible);
    for (const btn of buttons) {
        const text = (btn.innerText || btn.textContent || "").trim();
        if (text === "Continue" || text.includes("Continue")) {
            btn.click();
            return {
                ok: true,
                method: "clicked_continue"
            };
        }
    }
    for (const type of ["keydown", "keypress", "keyup"]) {
        input.dispatchEvent(new KeyboardEvent(type, {
            key: "Enter",
            code: "Enter",
            keyCode: 13,
            which: 13,
            bubbles: true
        }));
    }
    return {
        ok: true,
        method: "pressed_enter"
    };
    """
    try:
        result = slack_tab.run_js(js, workspace_url)
        print(f"Workspace submit result: {result}")
        time.sleep(5)
        return bool(result and result.get("ok"))
    except Exception as e:
        print(f"Failed entering Slack workspace: {e}")
        return False

def click_slack_sso_button_if_present(slack_tab):
    js = r"""
    function clean(s) {
        return (s || "").replace(/\s+/g, " ").trim();
    }
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (
            style.display === "none" ||
            style.visibility === "hidden" ||
            style.opacity === "0"
        ) {
            return false;
        }
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    const candidates = Array.from(document.querySelectorAll("button, a"))
        .filter(visible);
    const ssoTerms = [
        "sign in with company sso",
        "sign in with sso",
        "single sign-on",
        "single sign on",
        "continue with sso",
        "sso"
    ];
    for (const el of candidates) {
        const text = clean(el.innerText || el.textContent).toLowerCase();
        const aria = clean(el.getAttribute("aria-label")).toLowerCase();
        const title = clean(el.getAttribute("title")).toLowerCase();
        const combined = `${text} ${aria} ${title}`;
        for (const term of ssoTerms) {
            if (combined.includes(term)) {
                el.scrollIntoView({
                    block: "center",
                    inline: "center"
                });
                el.click();
                return {
                    ok: true,
                    text: clean(el.innerText || el.textContent),
                    term: term
                };
            }
        }
    }
    return {
        ok: false,
        reason: "SSO button not found"
    };
    """
    try:
        result = slack_tab.run_js(js)
        if result and result.get("ok"):
            print(f"Clicked Slack SSO button: {result}")
            time.sleep(5)
            return True
        return False
    except Exception as e:
        print(f"SSO button click failed: {e}")
        return False

def wait_for_slackbot(slack_tab, timeout=240):
    print("Waiting for Slackbot page...")
    end = time.time() + timeout
    last_url = ""
    workspace_submitted = False
    sso_clicked = False
    while time.time() < end:
        try:
            url = slack_tab.url
            if url != last_url:
                print(f"Slack URL: {url}")
                last_url = url
            body = slack_body_text(slack_tab)
            body_lower = body.lower()
            url_lower = url.lower()
            if (
                "Slackbot" in body
                and (
                    "Ask anything" in body
                    or "Message" in body
                    or "What can I help" in body
                )
            ):
                print("Slackbot detected.")
                return True
            if is_slack_workspace_signin_page(slack_tab) and not workspace_submitted:
                workspace_submitted = True
                for workspace_url in config.SLACK_WORKSPACE_URLS:
                    enter_slack_workspace_and_continue(slack_tab, workspace_url)
                    time.sleep(4)
                    body_after = slack_body_text(slack_tab)
                    url_after = slack_tab.url.lower()
                    if (
                        "Sign in with Company SSO" in body_after
                        or "SSO" in body_after
                        or "Enter email and password" in body_after
                        or config.SLACK_WORKSPACE_DOMAIN in url_after
                    ):
                        break
                continue
            if not sso_clicked:
                if click_slack_sso_button_if_present(slack_tab):
                    sso_clicked = True
                    continue
            if (
                "myaccess" in url_lower
                or "okta" in url_lower
                or "single sign-on" in body_lower
                or "multi-factor" in body_lower
                or "verification" in body_lower
                or "password" in body_lower
            ):
                print("Company SSO/MFA may be required. Complete it manually in the browser.")
                time.sleep(5)
                continue
        except Exception:
            pass
        time.sleep(2)
    print("Could not confirm Slackbot loaded.")
    print("If Slack SSO is still on screen, finish login manually, then rerun.")
    return False

def find_slack_composer(slack_tab, timeout=60):
    selectors = [
        'css:div[role="textbox"][contenteditable="true"]',
        'css:div.ql-editor[contenteditable="true"]',
        'css:[data-qa="message_input"] div[contenteditable="true"]',
        'css:[data-qa="message_input"]',
        'css:div[data-qa="message_input"]',
        'css:div[contenteditable="true"]',
    ]
    end = time.time() + timeout
    while time.time() < end:
        for selector in selectors:
            try:
                ele = slack_tab.ele(selector, timeout=2)
                if ele:
                    return ele
            except Exception:
                pass
        time.sleep(1)
    raise TimeoutError("Could not find Slack message composer.")

def focus_slack_composer(slack_tab):
    composer = find_slack_composer(slack_tab)
    try:
        composer.scroll.to_see()
    except Exception:
        pass
    time.sleep(0.5)
    try:
        composer.click()
    except Exception:
        try:
            composer.click(by_js=True)
        except Exception:
            pass
    time.sleep(0.5)
    return composer

def insert_text_into_slack(slack_tab, message):
    composer = focus_slack_composer(slack_tab)
    try:
        slack_tab.run_cdp("Input.insertText", text=message)
        time.sleep(1)
        return True
    except Exception as e:
        print(f"CDP insertText failed, trying composer.input(). Reason: {e}")
    try:
        composer.input(message)
        time.sleep(1)
        return True
    except Exception as e:
        print(f"composer.input() failed, trying JS fallback. Reason: {e}")
    try:
        escaped = (
            message.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        paragraphs = "".join(
            f"<p>{line if line else '<br>'}</p>"
            for line in escaped.splitlines()
        )
        ok = slack_tab.run_js(
            """
            const html = arguments[0];
            const candidates = [
                'div[role="textbox"][contenteditable="true"]',
                'div.ql-editor[contenteditable="true"]',
                '[data-qa="message_input"] div[contenteditable="true"]',
                'div[contenteditable="true"]'
            ];
            let editor = null;
            for (const selector of candidates) {
                editor = document.querySelector(selector);
                if (editor) {
                    break;
                }
            }
            if (!editor) {
                return false;
            }
            editor.focus();
            editor.innerHTML = html;
            editor.dispatchEvent(new InputEvent("input", {
                bubbles: true,
                cancelable: true,
                inputType: "insertText",
                data: editor.innerText
            }));
            editor.dispatchEvent(new Event("change", {
                bubbles: true
            }));
            return true;
            """,
            paragraphs,
        )
        time.sleep(1)
        return bool(ok)
    except Exception as e:
        print(f"JS fallback failed: {e}")
        return False

def click_slack_send_button(slack_tab):
    js = """
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (
            style.display === "none" ||
            style.visibility === "hidden" ||
            style.opacity === "0"
        ) {
            return false;
        }
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    const selectors = [
        'button[data-qa="texty_send_button"]',
        'button[aria-label="Send message"]',
        'button[aria-label*="Send"]',
        '[data-qa="texty_send_button"]'
    ];
    for (const selector of selectors) {
        const btn = document.querySelector(selector);
        if (
            btn &&
            visible(btn) &&
            !btn.disabled &&
            btn.getAttribute("aria-disabled") !== "true"
        ) {
            btn.click();
            return true;
        }
    }
    return false;
    """
    try:
        return bool(slack_tab.run_js(js))
    except Exception:
        return False

# ============================================================
# SLACK SNIPPET HELPERS START
# ============================================================

def slack_snippet_dialog_is_open(slack_tab):
    js = """
    const dialogs = Array.from(document.querySelectorAll('[role="dialog"], .c-dialog, .ReactModal__Content'));
    const hasSnippetDialog = dialogs.some(d => /snippet/i.test(d.innerText || d.textContent || ''));
    const hasCodeMirror = !!document.querySelector('.CodeMirror');
    return hasSnippetDialog || hasCodeMirror;
    """
    try:
        return bool(slack_tab.run_js(js))
    except Exception:
        return False

def wait_for_slack_snippet_dialog(slack_tab, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        if slack_snippet_dialog_is_open(slack_tab):
            return True
        time.sleep(1)
    return False

def press_enter_in_slack(slack_tab):
    try:
        slack_tab.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyDown",
            key="Enter",
            code="Enter",
            windowsVirtualKeyCode=13,
            nativeVirtualKeyCode=13,
        )
        slack_tab.run_cdp(
            "Input.dispatchKeyEvent",
            type="keyUp",
            key="Enter",
            code="Enter",
            windowsVirtualKeyCode=13,
            nativeVirtualKeyCode=13,
        )
        return True
    except Exception:
        pass
    try:
        return bool(slack_tab.run_js(
            """
            const el = document.activeElement;
            if (!el) return false;
            el.dispatchEvent(new KeyboardEvent('keydown', {
                key: 'Enter',
                code: 'Enter',
                keyCode: 13,
                which: 13,
                bubbles: true,
                cancelable: true
            }));
            el.dispatchEvent(new KeyboardEvent('keyup', {
                key: 'Enter',
                code: 'Enter',
                keyCode: 13,
                which: 13,
                bubbles: true,
                cancelable: true
            }));
            return true;
            """
        ))
    except Exception:
        return False

def open_slack_snippet_dialog(slack_tab):
    if slack_snippet_dialog_is_open(slack_tab):
        return True
    print("Opening Slack /snippet dialog...")
    inserted = insert_text_into_slack(slack_tab, "/snippet")
    if not inserted:
        print("Could not type /snippet into Slack composer.")
        return False
    time.sleep(1)
    press_enter_in_slack(slack_tab)
    return wait_for_slack_snippet_dialog(slack_tab, timeout=30)

def fill_slack_snippet(slack_tab, title, content):
    js = r"""
    const title = arguments[0];
    const content = arguments[1];
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    function setInputValue(input, value) {
        if (!input) return false;
        input.focus();
        const proto = input.tagName === 'TEXTAREA'
            ? window.HTMLTextAreaElement.prototype
            : window.HTMLInputElement.prototype;
        const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
        if (setter) {
            setter.call(input, value);
        } else {
            input.value = value;
        }
        input.dispatchEvent(new InputEvent('input', {
            bubbles: true,
            cancelable: true,
            inputType: 'insertText',
            data: value
        }));
        input.dispatchEvent(new Event('change', {
            bubbles: true
        }));
        return true;
    }
    const dialogs = Array.from(document.querySelectorAll('[role="dialog"], .c-dialog, .ReactModal__Content'));
    const dialog = dialogs.find(d => /snippet/i.test(d.innerText || d.textContent || '')) || document;
    const titleSelectors = [
        'input[aria-label="Name"]',
        'input[placeholder="Name"]',
        'input[name="title"]',
        'input[data-qa*="title"]',
        'input[data-qa*="name"]',
        'input[type="text"]'
    ];
    for (const selector of titleSelectors) {
        const input = dialog.querySelector(selector);
        if (input && visible(input)) {
            setInputValue(input, title);
            break;
        }
    }
    const codeMirrors = Array.from(dialog.querySelectorAll('.CodeMirror')).filter(visible);
    for (const cmEl of codeMirrors) {
        if (cmEl.CodeMirror) {
            cmEl.CodeMirror.focus();
            cmEl.CodeMirror.setValue(content);
            cmEl.CodeMirror.refresh();
            return true;
        }
    }
    const textareaSelectors = [
        '.CodeMirror textarea',
        'textarea[aria-label*="snippet" i]',
        'textarea[placeholder*="snippet" i]',
        'textarea'
    ];
    for (const selector of textareaSelectors) {
        const textarea = dialog.querySelector(selector);
        if (textarea) {
            return setInputValue(textarea, content);
        }
    }
    return false;
    """
    try:
        return bool(slack_tab.run_js(js, title, content))
    except Exception as e:
        print(f"Failed to fill Slack snippet dialog: {e}")
        return False

def click_create_slack_snippet(slack_tab):
    js = """
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    const buttons = Array.from(document.querySelectorAll('button'));
    const btn = buttons.find(b => {
        const text = (b.innerText || b.textContent || '').trim();
        return /create snippet/i.test(text) && visible(b) && !b.disabled && b.getAttribute('aria-disabled') !== 'true';
    });
    if (!btn) return false;
    btn.click();
    return true;
    """
    try:
        return bool(slack_tab.run_js(js))
    except Exception:
        return False

# ============================================================
# SLACK SNIPPET HELPERS END
# ============================================================

def send_case_details_to_slackbot(browser_page, details):
    message = prompt_builder.format_case_for_slackbot(details)
    slack_tab = open_slackbot_tab(browser_page)
    loaded = wait_for_slackbot(slack_tab)
    if not loaded:
        print("Slackbot was not confirmed loaded.")
        print("Complete Slack SSO manually, then rerun.")
        return False
    case_number = browser.clean_text(details.get("case_number_entered"))
    case_title = browser.clean_text(details.get("case_title"))
    snippet_title_parts = ["Case triage"]
    if case_number:
        snippet_title_parts.append(case_number)
    if case_title:
        snippet_title_parts.append(case_title[:80])
    snippet_title = " - ".join(snippet_title_parts)
    opened = open_slack_snippet_dialog(slack_tab)
    if not opened:
        print("Could not open Slack /snippet dialog.")
        print("Fallback: inserting case details into normal Slackbot composer.")
        inserted = insert_text_into_slack(slack_tab, message)
        if inserted:
            print("Case details inserted into normal Slackbot composer.")
            return True
        print("Failed to insert case details into Slack.")
        return False
    print("Pasting case details into Slack snippet content box...")
    filled = fill_slack_snippet(slack_tab, snippet_title, message)
    if not filled:
        print("Failed to paste into Slack snippet content box.")
        print("The /snippet dialog is open; paste manually if needed.")
        return False
    print("Case details pasted into Slack snippet dialog.")
    print(f"Snippet title: {snippet_title}")
    if config.SEND_TO_SLACKBOT:
        print("SEND_TO_SLACKBOT=True. Attempting to click Create Snippet...")
        created = click_create_slack_snippet(slack_tab)
        if created:
            print("Snippet created.")
            return True
        print("Could not click Create Snippet. Review the snippet and click Create Snippet manually.")
        return False
    print("SEND_TO_SLACKBOT=False. Review the snippet and click Create Snippet manually.")
    return True

