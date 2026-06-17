"""
Salesforce navigation: opening the case list, searching for a specific
case number, and clicking into it.

This module only handles getting to the right case page. Once there,
case_extraction.py takes over to pull the actual field values out of the
Lightning UI.
"""
import os
import time

from . import browser
from . import config


def wait_for_salesforce(tab, timeout=180):
    print("Waiting for Salesforce...")
    end = time.time() + timeout
    last_url = ""
    sso_redirect_domain = os.environ.get("SSO_REDIRECT_DOMAIN", "")
    while time.time() < end:
        try:
            url = tab.url
            if url != last_url:
                print(f"URL: {url}")
                last_url = url
            url_lower = url.lower()
            is_sso_redirect = bool(sso_redirect_domain) and sso_redirect_domain.lower() in url_lower
            if "force.com" in url_lower and not is_sso_redirect:
                print("Salesforce detected.")
                return True
        except Exception:
            pass
        time.sleep(2)
    raise TimeoutError("Timed out waiting for Salesforce.")

def open_cases_list(sf_tab):
    print("\nOpening My Open Cases first...")
    sf_tab.get(config.CASES_URL)
    wait_for_salesforce(sf_tab)
    browser.wait_for_document_ready(sf_tab, timeout=30)
    print("Waiting for My Open Cases list...")
    found = browser.wait_until_body_contains(
        sf_tab,
        ["My Open Cases", "My Open Cases - ISG", "Case Title", "Next Customer Contact"],
        timeout=60,
    )
    if found:
        print("Case list detected.")
    else:
        print("Could not confirm case list text, continuing anyway.")
    browser.close_notification_prompt_if_present(sf_tab)
    time.sleep(2)

def find_list_search_box(sf_tab, timeout=30):
    selectors = [
        'css:input[placeholder="Search this list..."]',
        'css:input[placeholder*="Search this list"]',
        'css:input[aria-label*="Search this list"]',
        'css:input[title*="Search this list"]',
    ]
    end = time.time() + timeout
    while time.time() < end:
        for selector in selectors:
            try:
                ele = sf_tab.ele(selector, timeout=2)
                if ele:
                    return ele
            except Exception:
                pass
        time.sleep(1)
    return None

def search_current_list_for_case(sf_tab, case_number):
    print(f"Searching current list for case {case_number}...")
    search_box = find_list_search_box(sf_tab)
    if not search_box:
        print("Could not find 'Search this list...' box.")
        return False
    try:
        search_box.scroll.to_see()
    except Exception:
        pass
    time.sleep(0.5)
    try:
        search_box.click()
    except Exception:
        try:
            search_box.click(by_js=True)
        except Exception:
            pass
    time.sleep(0.5)
    try:
        search_box.clear()
    except Exception:
        try:
            sf_tab.run_js(
                """
                const el = arguments[0];
                el.value = "";
                el.dispatchEvent(new Event("input", {bubbles: true}));
                el.dispatchEvent(new Event("change", {bubbles: true}));
                """,
                search_box,
            )
        except Exception:
            pass
    time.sleep(0.3)
    try:
        search_box.input(case_number)
    except Exception:
        sf_tab.run_js(
            """
            const el = arguments[0];
            const val = arguments[1];
            el.value = val;
            el.dispatchEvent(new Event("input", {bubbles: true}));
            el.dispatchEvent(new Event("change", {bubbles: true}));
            """,
            search_box,
            case_number,
        )
    time.sleep(0.5)
    try:
        search_box.input("\n")
    except Exception:
        sf_tab.run_js(
            """
            const el = arguments[0];
            for (const type of ["keydown", "keypress", "keyup"]) {
                el.dispatchEvent(new KeyboardEvent(type, {
                    key: "Enter",
                    code: "Enter",
                    keyCode: 13,
                    which: 13,
                    bubbles: true
                }));
            }
            """,
            search_box,
        )
    print("Waiting for filtered list results...")
    time.sleep(5)
    return True

def click_visible_case_number(sf_tab, case_number, timeout=20):
    print(f"Trying to click visible case number: {case_number}")
    end = time.time() + timeout
    while time.time() < end:
        try:
            ele = sf_tab.ele(
                f'xpath://a[normalize-space()="{case_number}"]',
                timeout=2,
            )
            if ele:
                print("Found exact case-number anchor with XPath.")
                try:
                    ele.scroll.to_see()
                except Exception:
                    pass
                time.sleep(0.3)
                try:
                    ele.click()
                    time.sleep(5)
                    return True
                except Exception as e:
                    print(f"Normal click failed: {e}")
                try:
                    ele.click(by_js=True)
                    time.sleep(5)
                    return True
                except Exception as e:
                    print(f"JS click failed: {e}")
        except Exception:
            pass
        try:
            result = sf_tab.run_js(
                r"""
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
                const caseNumber = arguments[0];
                const links = Array.from(document.querySelectorAll("a"))
                    .filter(visible);
                for (const a of links) {
                    const text = clean(a.innerText || a.textContent);
                    if (text === caseNumber) {
                        a.scrollIntoView({
                            block: "center",
                            inline: "center"
                        });
                        const rect = a.getBoundingClientRect();
                        const x = rect.left + rect.width / 2;
                        const y = rect.top + rect.height / 2;
                        for (const type of ["mouseover", "mousemove", "mousedown", "mouseup", "click"]) {
                            a.dispatchEvent(new MouseEvent(type, {
                                view: window,
                                bubbles: true,
                                cancelable: true,
                                clientX: x,
                                clientY: y
                            }));
                        }
                        try {
                            a.click();
                        } catch (e) {}
                        return {
                            ok: true,
                            text: text,
                            href: a.href || ""
                        };
                    }
                }
                return {
                    ok: false,
                    reason: "exact visible case anchor not found"
                };
                """,
                case_number,
            )
            print(f"JS visible click result: {result}")
            if result and result.get("ok"):
                time.sleep(5)
                return True
        except Exception as e:
            print(f"JS visible click exception: {e}")
        time.sleep(1)
    print(f"Could not click visible case number: {case_number}")
    return False

def find_case_href_by_case_number(sf_tab, case_number):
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
    const caseNumber = arguments[0];
    const links = Array.from(document.querySelectorAll("a")).filter(visible);
    for (const a of links) {
        const text = clean(a.innerText || a.textContent);
        const href = a.href || "";
        if (text === caseNumber && href) {
            return href;
        }
    }
    for (const a of links) {
        const text = clean(a.innerText || a.textContent);
        const href = a.href || "";
        if (text.includes(caseNumber) && href) {
            return href;
        }
    }
    for (const a of links) {
        const href = a.href || "";
        if (!href.includes("/lightning/r/Case/")) {
            continue;
        }
        const row = a.closest("tr, [role='row'], .slds-hint-parent");
        if (!row) {
            continue;
        }
        const rowText = clean(row.innerText || row.textContent);
        if (rowText.includes(caseNumber)) {
            return href;
        }
    }
    for (const a of links) {
        const href = a.href || "";
        if (!href.includes("/lightning/r/Case/")) {
            continue;
        }
        let container = a;
        for (let i = 0; i < 10 && container; i++) {
            const text = clean(container.innerText || container.textContent);
            if (text.includes(caseNumber)) {
                return href;
            }
            container = container.parentElement;
        }
    }
    return "";
    """
    try:
        return browser.clean_text(sf_tab.run_js(js, case_number))
    except Exception:
        return ""

def scroll_salesforce_list_down(sf_tab):
    js = r"""
    const containers = Array.from(document.querySelectorAll(
        '.slds-scrollable_y, .slds-scrollable, [class*="scroll"], [class*="Scroller"], lightning-datatable, div'
    ));
    let didScroll = false;
    for (const el of containers) {
        try {
            if (el.scrollHeight > el.clientHeight + 100) {
                const before = el.scrollTop;
                el.scrollTop = el.scrollTop + Math.max(400, el.clientHeight * 0.8);
                if (el.scrollTop !== before) {
                    didScroll = true;
                }
            }
        } catch (e) {}
    }
    try {
        const beforeWindow = window.scrollY;
        window.scrollBy(0, 600);
        if (window.scrollY !== beforeWindow) {
            didScroll = true;
        }
    } catch (e) {}
    return didScroll;
    """
    try:
        return bool(sf_tab.run_js(js))
    except Exception:
        return False

def find_case_href_by_scrolling(sf_tab, case_number, max_scrolls=25):
    print(f"Trying scroll search for case {case_number}...")
    seen_positions = set()
    for i in range(max_scrolls):
        href = find_case_href_by_case_number(sf_tab, case_number)
        if href:
            print(f"Found case after scrolling {i} time(s).")
            return href
        try:
            pos = sf_tab.run_js(
                """
                return JSON.stringify({
                    y: window.scrollY,
                    h: document.body ? document.body.innerText.length : 0
                });
                """
            )
        except Exception:
            pos = ""
        if pos in seen_positions:
            print("Scroll position/text repeated; stopping scroll search.")
            break
        seen_positions.add(pos)
        did_scroll = scroll_salesforce_list_down(sf_tab)
        if not did_scroll:
            print("Could not scroll list further.")
            break
        time.sleep(1.5)
    return ""

def current_page_matches_case_number(sf_tab, case_number, timeout=20):
    """
    Confirms the currently opened Salesforce record appears to be the requested case.
    This prevents stale Salesforce list hrefs from opening a different SR.
    """
    end = time.time() + timeout
    while time.time() < end:
        try:
            url = sf_tab.url
        except Exception:
            url = ""
        body = browser.clean_text(browser.get_body_text(sf_tab))
        if "/lightning/r/Case/" in url and case_number in body:
            return True
        time.sleep(1)
    return False

def open_href_and_validate(sf_tab, href, case_number, label):
    """
    Opens a Case href and validates that the loaded page contains the requested case number.
    """
    if not href:
        return False
    print(f"{label}: {href}")
    sf_tab.get(href)
    browser.wait_for_document_ready(sf_tab, timeout=20)
    time.sleep(4)
    print(f"Current URL after href open: {sf_tab.url}")
    if current_page_matches_case_number(sf_tab, case_number, timeout=15):
        print(f"Validated opened Salesforce case contains requested case number: {case_number}")
        return True
    print("")
    print("WARNING: Opened Salesforce record did not validate against requested case number.")
    print(f"Requested case number: {case_number}")
    print(f"Opened URL: {sf_tab.url}")
    print("Rejecting this record to avoid triaging the wrong SR.")
    print("")
    return False

def click_case_and_validate(sf_tab, case_number, timeout=15, label="case click"):
    """
    Clicks an exact visible case-number anchor and validates the opened page.
    """
    old_url = sf_tab.url
    clicked = click_visible_case_number(sf_tab, case_number, timeout=timeout)
    if not clicked:
        return False
    browser.wait_for_document_ready(sf_tab, timeout=20)
    time.sleep(3)
    print(f"Current URL after {label}: {sf_tab.url}")
    if current_page_matches_case_number(sf_tab, case_number, timeout=15):
        print(f"Validated opened Salesforce case contains requested case number: {case_number}")
        return True
    print("")
    print("WARNING: Click did not validate the requested case.")
    print(f"Requested case number: {case_number}")
    print(f"Old URL: {old_url}")
    print(f"Current URL: {sf_tab.url}")
    print("Rejecting this click result to avoid triaging the wrong SR.")
    print("")
    return False

def open_case_by_number(sf_tab, case_number):
    """
    Safer Salesforce case opener.
    Important behavior:
    - Search the list first to reduce stale-row risk.
    - Validate the opened Case page contains the requested SR before returning True.
    - Never trust a visible href unless the opened record validates.
    """
    print(f"\nLooking for case number: {case_number}")
    # Always start by using Salesforce list search to avoid stale visible rows.
    print("Using list search first to avoid stale visible Salesforce rows...")
    searched = search_current_list_for_case(sf_tab, case_number)
    if searched:
        time.sleep(2)
        if click_case_and_validate(sf_tab, case_number, timeout=15, label="list-search click"):
            print("Case opened after list search click.")
            return True
        href = find_case_href_by_case_number(sf_tab, case_number)
        if href:
            if open_href_and_validate(sf_tab, href, case_number, "Found href after list search"):
                return True
    # If list search failed, try exact visible click, but still validate.
    print("List search did not validate. Trying exact visible case-number click...")
    if click_case_and_validate(sf_tab, case_number, timeout=10, label="visible click"):
        print("Case opened by visible click.")
        return True
    # Last resort: scroll search, but still validate.
    print("Visible click did not validate. Trying scroll search...")
    href = find_case_href_by_scrolling(sf_tab, case_number, max_scrolls=25)
    if href:
        if open_href_and_validate(sf_tab, href, case_number, "Found href after scrolling"):
            return True
    print(f"Failed to open and validate case {case_number} in current My Open Cases list.")

