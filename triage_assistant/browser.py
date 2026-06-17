"""
Generic, page-agnostic browser helpers built on DrissionPage.

Nothing in this module knows about Salesforce or Slack specifically —
it's the small toolkit (connect, wait for ready, read body text, dismiss
notification popups) that the Salesforce- and Slack-specific modules
build on top of.
"""
import re
import time

from DrissionPage import ChromiumPage, ChromiumOptions

from . import config


def clean_text(value):
    """Collapse whitespace and strip. Safe on None."""
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def connect_to_open_chrome():
    """
    Attach to an already-running Chrome instance over the Chrome DevTools
    Protocol (port 9222). The user logs into Salesforce/Slack once in that
    window; the script never sees or handles credentials.
    """
    co = ChromiumOptions()
    co.set_local_port(9222)
    return ChromiumPage(co)


def get_body_text(tab, save_debug=False):
    try:
        text = tab.run_js("return document.body ? document.body.innerText : '';") or ""
    except Exception:
        text = ""
    if save_debug:
        with open(config.DEBUG_TXT, "w", encoding="utf-8") as f:
            f.write(text)
    return text


def wait_for_document_ready(tab, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        try:
            ready = tab.run_js("return document.readyState;")
            if ready == "complete":
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


def wait_until_body_contains(tab, text_options, timeout=60):
    if isinstance(text_options, str):
        text_options = [text_options]
    end = time.time() + timeout
    while time.time() < end:
        body = clean_text(get_body_text(tab))
        for text in text_options:
            if text in body:
                return True
        time.sleep(1)
    return False


def close_notification_prompt_if_present(tab):
    try:
        tab.run_js(
            """
            for (const btn of Array.from(document.querySelectorAll('button'))) {
                const t = (btn.innerText || btn.textContent || '').trim();
                if (t === 'Block' || t === 'No Thanks' || t === 'Not Now') {
                    btn.click();
                    return true;
                }
            }
            return false;
            """
        )
    except Exception:
        pass
