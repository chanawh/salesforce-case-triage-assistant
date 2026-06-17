"""
Salesforce case field extraction.

Salesforce's Lightning UI renders the same field differently depending on
page layout, user permissions, and which component type owns the field
(an Aura/LWC container, a plain textarea, a rich-text display, or just
text sitting in the page body). Rather than betting on one selector, the
Case Description specifically is pulled with four independent strategies
and the most complete result wins:

  1. Targeted DOM search for Lightning Web Component field containers
  2. Direct .value read for textarea-backed fields (React-controlled inputs)
  3. Rich-text output field extraction
  4. Full-page text extraction with label-based slicing (last-resort fallback)

extract_case_details() ties it together: it pulls every field in
config.DETAIL_LABELS via the DOM and via body-text parsing, merges the
two, then layers the four description-specific strategies on top via
merge_case_description_all().
"""
import re
import time

from . import browser
from . import config


def details_content_visible(sf_tab):
    body = browser.clean_text(browser.get_body_text(sf_tab))
    return (
        "Case Title" in body
        and (
            "Case Description" in body
            or "Case Attributes" in body
            or "Case Age" in body
        )
    )

def details_tab_already_selected(sf_tab):
    js = """
    function clean(s) {
        return (s || "").replace(/\\s+/g, " ").trim();
    }
    const candidates = Array.from(document.querySelectorAll(
        "a, button, [role='tab']"
    ));
    for (const el of candidates) {
        const text = clean(el.innerText || el.textContent);
        const label = clean(el.getAttribute("data-label"));
        const title = clean(el.getAttribute("title"));
        const selected = el.getAttribute("aria-selected");
        if (
            (text === "Details" || label === "Details" || title === "Details") &&
            selected === "true"
        ) {
            return true;
        }
    }
    return false;
    """
    try:
        return bool(sf_tab.run_js(js))
    except Exception:
        return False

def click_details_tab_if_needed(sf_tab, timeout=12):
    print("Checking Details tab...")
    if details_tab_already_selected(sf_tab):
        print("Details tab is already selected.")
        return True
    if details_content_visible(sf_tab):
        print("Details content already visible.")
        return True
    print("Details not active yet. Trying to click Details tab...")
    end = time.time() + timeout
    while time.time() < end:
        browser.close_notification_prompt_if_present(sf_tab)
        try:
            ele = sf_tab.ele(
                'xpath://a[normalize-space()="Details" or @data-label="Details" or @title="Details"]',
                timeout=2,
            )
            if ele:
                try:
                    ele.scroll.to_see()
                except Exception:
                    pass
                try:
                    ele.click()
                except Exception:
                    ele.click(by_js=True)
                time.sleep(2)
                if details_content_visible(sf_tab) or details_tab_already_selected(sf_tab):
                    print("Details tab selected.")
                    return True
        except Exception:
            pass
        try:
            clicked = sf_tab.run_js(
                """
                function clean(s) {
                    return (s || "").replace(/\\s+/g, " ").trim();
                }
                const candidates = Array.from(document.querySelectorAll(
                    "a, button, [role='tab']"
                ));
                for (const el of candidates) {
                    const text = clean(el.innerText || el.textContent);
                    const label = clean(el.getAttribute("data-label"));
                    const title = clean(el.getAttribute("title"));
                    if (text === "Details" || label === "Details" || title === "Details") {
                        el.scrollIntoView({block: "center", inline: "center"});
                        el.click();
                        return true;
                    }
                }
                return false;
                """
            )
            if clicked:
                time.sleep(2)
                if details_content_visible(sf_tab) or details_tab_already_selected(sf_tab):
                    print("Details tab selected by JS.")
                    return True
        except Exception:
            pass
        time.sleep(1)
    print("Could not click Details tab, continuing extraction anyway.")
    return False

def extract_details_dom(sf_tab, labels):
    """
    Robust Salesforce Lightning Details-tab extractor.
    Collects visible label/value pairs from Salesforce layout items, then scrolls
    through the Details tab to capture lower fields such as Asset, Serial Number,
    Product, Software Version, and Account Name.
    Returns normalized snake_case keys.
    """
    def key_for(label):
        label = browser.clean_text(label)
        label = label.replace("/", " ")
        label = label.replace("-", " ")
        label = re.sub(r"[^a-zA-Z0-9]+", "_", label).strip("_").lower()
        return label
    out = {}
    js_collect = r"""
    const wantedLabels = arguments[0].map(x => String(x || '').trim().toLowerCase());
    function clean(s) {
        return String(s || '')
            .replace(/\u00a0/g, ' ')
            .replace(/\s+/g, ' ')
            .trim();
    }
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    function removeNoise(text) {
        text = clean(text);
        text = text.replace(/\bEdit\b/g, ' ');
        text = text.replace(/\bHelp\b/g, ' ');
        text = text.replace(/\bOpen Link\b/g, ' ');
        text = text.replace(/\bPreview\b/g, ' ');
        text = text.replace(/\s+/g, ' ').trim();
        return text;
    }
    function getFieldValue(item, labelText) {
        const clone = item.cloneNode(true);
        for (const selector of [
            'label',
            '.slds-form-element__label',
            'button',
            'lightning-button-icon',
            'lightning-helptext',
            'lightning-icon',
            'svg',
            '[role="tooltip"]',
            '.slds-assistive-text',
            '.test-id__field-label'
        ]) {
            clone.querySelectorAll(selector).forEach(e => e.remove());
        }
        let value = '';
        const valueSelectors = [
            '.slds-form-element__control',
            '.slds-form-element__static',
            'lightning-formatted-text',
            'lightning-formatted-url',
            'lightning-formatted-phone',
            'lightning-formatted-email',
            'a',
            'span'
        ];
        for (const selector of valueSelectors) {
            const candidates = Array.from(item.querySelectorAll(selector)).filter(visible);
            for (const candidate of candidates) {
                let t = clean(
                    candidate.innerText ||
                    candidate.textContent ||
                    candidate.getAttribute('title') ||
                    candidate.getAttribute('aria-label') ||
                    ''
                );
                if (!t) continue;
                if (t.toLowerCase() === clean(labelText).toLowerCase()) continue;
                if (/^(edit|help|open link|preview)$/i.test(t)) continue;
                value = t;
                break;
            }
            if (value) break;
        }
        if (!value) {
            value = clean(clone.innerText || clone.textContent || '');
        }
        value = removeNoise(value);
        const escaped = labelText.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        value = value.replace(new RegExp('^' + escaped + '\\s*', 'i'), '').trim();
        for (const wanted of wantedLabels) {
            if (!wanted || wanted === clean(labelText).toLowerCase()) continue;
            const labelEscaped = wanted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
            const re = new RegExp('\\s+' + labelEscaped + '(?:\\s|$)', 'i');
            const match = value.match(re);
            if (match && match.index > 0) {
                value = clean(value.slice(0, match.index));
            }
        }
        const boolMatch = value.match(/^(True|False|Yes|No)\b/i);
        if (boolMatch && value.length > boolMatch[1].length + 8) {
            value = boolMatch[1];
        }
        return clean(value);
    }
    function labelFromItem(item) {
        const selectors = [
            '.slds-form-element__label',
            'label',
            '.test-id__field-label',
            '[data-aura-class*="fieldLabel"]',
            'span'
        ];
        for (const selector of selectors) {
            const candidates = Array.from(item.querySelectorAll(selector)).filter(visible);
            for (const candidate of candidates) {
                const t = clean(
                    candidate.innerText ||
                    candidate.textContent ||
                    candidate.getAttribute('title') ||
                    candidate.getAttribute('aria-label') ||
                    ''
                );
                if (!t) continue;
                if (/^(edit|help|open link|preview)$/i.test(t)) continue;
                if (wantedLabels.includes(t.toLowerCase())) {
                    return t;
                }
            }
        }
        return '';
    }
    const output = {};
    const itemSelectors = [
        'records-record-layout-item',
        'force-record-layout-item',
        'records-record-layout-row',
        '.slds-form-element',
        '[data-target-selection-name]'
    ];
    const items = [];
    for (const selector of itemSelectors) {
        document.querySelectorAll(selector).forEach(el => {
            if (visible(el)) items.push(el);
        });
    }
    for (const item of items) {
        const label = labelFromItem(item);
        if (!label) continue;
        const labelLower = clean(label).toLowerCase();
        if (!wantedLabels.includes(labelLower)) continue;
        const value = getFieldValue(item, label);
        if (value && !output[label]) {
            output[label] = value;
        }
    }
    return output;
    """
    js_scroll = r"""
    function visible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (style.display === 'none' || style.visibility === 'hidden') return false;
        return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
    }
    const candidates = Array.from(document.querySelectorAll(
        '.slds-scrollable_y, .slds-scrollable, [class*="scroll"], [class*="Scroller"], main, body, html, div'
    )).filter(visible);
    let best = document.scrollingElement || document.documentElement;
    for (const el of candidates) {
        if (el.scrollHeight && el.clientHeight && el.scrollHeight > el.clientHeight + 200) {
            if (!best || el.scrollHeight > best.scrollHeight) {
                best = el;
            }
        }
    }
    const before = best.scrollTop || window.scrollY || 0;
    const amount = Math.max(500, Math.floor((best.clientHeight || window.innerHeight || 800) * 0.8));
    if (best === document.scrollingElement || best === document.documentElement || best === document.body) {
        window.scrollBy(0, amount);
        return window.scrollY || document.documentElement.scrollTop || 0;
    }
    best.scrollTop = before + amount;
    return best.scrollTop;
    """
    js_scroll_top = r"""
    const els = Array.from(document.querySelectorAll(
        '.slds-scrollable_y, .slds-scrollable, [class*="scroll"], [class*="Scroller"], main, body, html, div'
    ));
    for (const el of els) {
        try { el.scrollTop = 0; } catch (e) {}
    }
    try { window.scrollTo(0, 0); } catch (e) {}
    return true;
    """
    try:
        sf_tab.run_js(js_scroll_top)
        time.sleep(0.5)
    except Exception:
        pass
    for _ in range(8):
        try:
            found = sf_tab.run_js(js_collect, labels) or {}
        except Exception:
            found = {}
        for label, value in found.items():
            key = key_for(label)
            if key not in out and browser.clean_text(value):
                out[key] = browser.clean_text(value)
        try:
            sf_tab.run_js(js_scroll)
            time.sleep(0.6)
        except Exception:
            break
    try:
        sf_tab.run_js(js_scroll_top)
    except Exception:
        pass
    return out

def extract_case_description_from_body(body_text):
    """
    Extract full multiline Salesforce Case Description from visible page text.
    Salesforce rich/multiline fields often render as:
        Case Description
        line 1
        line 2
        line 3
        Case Age
    Do NOT use browser.clean_text() on the whole body before parsing, because that
    destroys line boundaries and causes only the first line to be captured.
    """
    if not body_text:
        return ""
    stop_labels = [
        "Case Age",
        "Case Origin",
        "Case Type",
        "Case Source",
        "Issue Type",
        "Customer Preferred Language",
        "Case Owner",
        "Case Backup",
        "Status",
        "Next Customer Contact",
        "Profiling Reason",
        "Profiling Detail",
        "Data Impact",
        "Customer Temperature",
        "Case Priority",
        "Environment",
        "Sub-Environment",
        "Sub Environment",
        "Contacts",
        "Asset and Account",
    ]
    raw_lines = body_text.splitlines()
    lines = []
    for line in raw_lines:
        line = browser.clean_text(line)
        if not line:
            continue
        if line.lower() in {"edit", "help", "open link", "preview"}:
            continue
        # Ignore standalone edit/help artifacts.
        if line.startswith("Edit "):
            continue
        lines.append(line)
    collecting = False
    collected = []
    for line in lines:
        if not collecting:
            if line == "Case Description":
                collecting = True
                continue
            # Same-line fallback: "Case Description value..."
            if line.startswith("Case Description "):
                value = line[len("Case Description "):].strip()
                if value:
                    collected.append(value)
                collecting = True
                continue
        else:
            if any(line == label for label in stop_labels):  # exact match only - avoid cutting off descriptions that start with label words
                break
            # Skip Salesforce inline UI artifacts.
            if line.lower() in {"edit case description", "edit"}:
                continue
            collected.append(line)
    description = "\n".join(collected).strip()
    # Clean obvious trailing edit text without collapsing the whole multiline field.
    description = re.sub(r"\s*Edit Case Description\s*$", "", description, flags=re.I).strip()
    description = re.sub(r"\s*Edit\s*$", "", description, flags=re.I).strip()
    return description

def extract_details_from_body_text(body_text, labels):
    """
    Line-based fallback parser for Salesforce Details tab.
    This is safer than flattening all whitespace because fields like Case
    Description are multiline/rich text.
    """
    out = {label: "" for label in labels}
    if not body_text:
        return out
    label_set = {browser.clean_text(label).lower(): label for label in labels}
    raw_lines = body_text.splitlines()
    lines = []
    for line in raw_lines:
        line = browser.clean_text(line)
        if not line:
            continue
        if line.lower() in {"edit", "help", "open link", "preview"}:
            continue
        if line.startswith("Edit "):
            continue
        lines.append(line)
    def is_label(line):
        return browser.clean_text(line).lower() in label_set
    def clean_value(value):
        value = browser.clean_text(value)
        if not value:
            return ""
        if value.lower() in {"edit", "help", "open link", "preview"}:
            return ""
        if value.lower().startswith("help "):
            value = value[5:].strip()
        if " Edit " in value:
            value = value.split(" Edit ", 1)[0].strip()
        return browser.clean_text(value)
    for i, line in enumerate(lines):
        line_lower = line.lower()
        # Exact label on its own line.
        if line_lower in label_set:
            label = label_set[line_lower]
            if label == "Case Description":
                out[label] = extract_case_description_from_body(body_text)
                continue
            # Find next useful line before the next label.
            for j in range(i + 1, min(i + 8, len(lines))):
                candidate = lines[j]
                if is_label(candidate):
                    break
                candidate = clean_value(candidate)
                if candidate:
                    out[label] = candidate
                    break
            continue
        # Same-line pattern: "Label value"
        # Sort labels by length so "Customer Temperature Indicator" wins
        # before "Customer Temperature".
        for label in sorted(labels, key=len, reverse=True):
            label_clean = browser.clean_text(label)
            prefix = label_clean + " "
            if line.lower().startswith(prefix.lower()):
                value = clean_value(line[len(prefix):])
                if label == "Case Description":
                    full_desc = extract_case_description_from_body(body_text)
                    out[label] = full_desc or value
                elif value:
                    out[label] = value
                break
    if not out.get("Case Description"):
        out["Case Description"] = extract_case_description_from_body(body_text)
    return out

def get_case_record_id_from_url(url):
    m = re.search(r"/lightning/r/Case/([a-zA-Z0-9]{15,18})/view", url)
    if m:
        return m.group(1)
    return ""

def extract_case_details(sf_tab, case_number):
    click_details_tab_if_needed(sf_tab)
    time.sleep(2)
    body_text = browser.get_body_text(sf_tab, save_debug=True)
    dom_details = extract_details_dom(sf_tab, config.DETAIL_LABELS)
    body_details = extract_details_from_body_text(body_text, config.DETAIL_LABELS)
    merged = {}
    for label in config.DETAIL_LABELS:
        merged[label] = browser.clean_text(
            dom_details.get(label)
            or body_details.get(label)
            or ""
        )
    # Case Description is often a rich/multiline Salesforce field.
    # DOM extraction may capture only the first line, while body-text parsing
    # usually captures the full visible description between Case Description and Case Age.
    dom_case_description = browser.clean_text(dom_details.get("Case Description"))
    body_case_description = browser.clean_text(body_details.get("Case Description"))
    if body_case_description and len(body_case_description) > len(dom_case_description):
        best_case_description = body_case_description
    else:
        best_case_description = dom_case_description or body_case_description
    row = {
        "case_number_entered": case_number,
        "case_url": sf_tab.url,
        "case_record_id": get_case_record_id_from_url(sf_tab.url),
        "case_title": merged.get("Case Title", ""),
        "case_description": best_case_description,
        "case_age": merged.get("Case Age", ""),
        "case_origin": merged.get("Case Origin", ""),
        "case_type": merged.get("Case Type", ""),
        "case_source": merged.get("Case Source", ""),
        "next_customer_contact": merged.get("Next Customer Contact", ""),
        "profiling_reason": merged.get("Profiling Reason", ""),
        "profiling_detail": merged.get("Profiling Detail", ""),
        "data_impact": merged.get("Data Impact", ""),
        "customer_temperature": merged.get("Customer Temperature", ""),
        "customer_temperature_indicator": merged.get("Customer Temperature Indicator", ""),
        "case_priority": merged.get("Case Priority", ""),
        "environment": merged.get("Environment", ""),
        "sub_environment": merged.get("Sub Environment", ""),
        "escalated": merged.get("Escalated", ""),
        "intervention": merged.get("Intervention", ""),
    }
    return row
def clean_salesforce_extracted_value(key, value):
    """
    Removes common Salesforce Lightning Details-page extraction noise:
    - trailing Edit links
    - neighboring field labels appended into the value
    - Help/Next icon text
    - duplicated boolean field text
    """
    key = browser.clean_text(key)
    value = browser.clean_text(value)
    if not value:
        return ""
    # Common blank/help artifacts from Salesforce Lightning.
    if value.lower() in {"help", "next", "help next", "edit", "none edit"}:
        return ""
    # Remove simple leading help artifact.
    if value.lower().startswith("help "):
        value = value[5:].strip()
    # Most contamination begins after Salesforce's inline Edit control.
    # Examples:
    #   "Medium Edit Case"
    #   "Investigation Edit Profiling Detail Data Impact False..."
    #   "screen goes blank ... Edit Case"
    if " Edit " in value:
        value = value.split(" Edit ", 1)[0].strip()
    # If another known field label is appended, cut at that label.
    labels = [
        "Case Title",
        "Subject",
        "Case Description",
        "Description",
        "Problem Description",
        "Problem Statement",
        "Customer Problem Description",
        "Issue Description",
        "Error Message",
        "Exact Error",
        "Case Age",
        "Case Origin",
        "Case Type",
        "Case Source",
        "Issue Type",
        "Status",
        "Status Reason",
        "Next Customer Contact",
        "Profiling Reason",
        "Profiling Detail",
        "Data Impact",
        "Customer Temperature",
        "Customer Temperature Indicator",
        "Case Priority",
        "Priority",
        "Severity",
        "Environment",
        "Sub-Environment",
        "Sub Environment",
        "Escalated",
        "Intervention",
        "Proactive Awareness",
        "External SR Number",
        "Legacy SR",
        "Account Name",
        "Account",
        "Account Type",
        "Location Name",
        "Location ID",
        "Asset",
        "Asset Name",
        "Serial Number",
        "Asset Serial Number",
        "Service Tag",
        "Install Base",
        "Product",
        "Product Family",
        "Product Model",
        "Software Version",
        "Platform Version",
        "Current Version",
        "Target Version",
        "Recent Changes",
        "Customer Impact",
        "Business Impact",
        "DU/DL",
        "Data Unavailable",
        "Data Loss",
    ]
    key_label = key.replace("_", " ").lower()
    cut_at = None
    for label in labels:
        if label.lower() == key_label:
            continue
        marker = " " + label
        idx = value.lower().find(marker.lower())
        if idx > 0:
            if cut_at is None or idx < cut_at:
                cut_at = idx
    if cut_at is not None:
        value = value[:cut_at].strip()
    # Boolean-style fields should be compact.
    boolish_keys = {
        "data_impact",
        "data_unavailable",
        "data_loss",
        "escalated",
        "intervention",
        "proactive_awareness",
        "field_assist",
        "dse_enabled",
        "registered_contact_eligible",
        "safety_issue",
    }
    if key in boolish_keys:
        first = value.split()[0] if value.split() else ""
        if first.lower() in {"true", "false", "yes", "no"}:
            return first
    # If any value starts with a boolean then has label junk, keep the boolean.
    first = value.split()[0] if value.split() else ""
    if first.lower() in {"true", "false", "yes", "no"} and len(value.split()) > 1:
        return first
    return browser.clean_text(value)

def clean_salesforce_extracted_details(details):
    cleaned = {}
    for key, value in details.items():
        cleaned[key] = clean_salesforce_extracted_value(key, value)
    return cleaned
# SALESFORCE CLEANUP END
# EXTRACTED CASE VALIDATION START

def validate_extracted_case_matches(details, requested_case_number):
    """
    Final safety check before printing/sending to Slackbot.
    Stops if Case Title starts with a different SR number than requested.
    """
    requested_case_number = browser.clean_text(requested_case_number)
    case_title = browser.clean_text(details.get("case_title"))
    case_url = browser.clean_text(details.get("case_url"))
    m = re.match(r"^\s*(\d{8,10})\b", case_title)
    if m:
        opened_case_number = m.group(1)
        if opened_case_number != requested_case_number:
            print("")
            print("ERROR: WRONG SALESFORCE CASE EXTRACTED.")
            print(f"Requested case number: {requested_case_number}")
            print(f"Extracted Case Title starts with: {opened_case_number}")
            print(f"Extracted Case Title: {case_title}")
            print(f"Case URL: {case_url}")
            print("")
            print("Stopping before Slackbot paste to avoid triaging the wrong SR.")
            print("")
            return False
    return True
# EXTRACTED CASE VALIDATION END
# FINAL CASE DESCRIPTION FIX START

def clean_multiline_text(value):
    """
    Preserve meaningful line breaks while trimming Salesforce UI whitespace.
    """
    if value is None:
        return ""
    value = str(value).replace("\r", "")
    lines = []
    for line in value.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()

def extract_case_description_final(sf_tab):
    """
    Directly extracts the full Salesforce Case Description.
    Key points:
    - Find exact 'Case Description' label.
    - Walk to closest Salesforce field container.
    - Read .test-id__field-value / .slds-form-element__static directly.
    - Use textContent first because Salesforce may hide full text from innerText.
    - Do not require the value element to be visible.
    """
    js = r"""
    function cleanLines(s) {
        return String(s || '')
            .replace(/\u00a0/g, ' ')
            .replace(/\r/g, '')
            .replace(/[ \t]+/g, ' ')
            .replace(/\n[ \t]+/g, '\n')
            .replace(/\n{3,}/g, '\n\n')
            .trim();
    }
    function cleanFlat(s) {
        return String(s || '').replace(/\s+/g, ' ').trim();
    }
    function stripNoise(s) {
        s = cleanLines(s);
        s = s.replace(/^Case Description\s*/i, '');
        s = s.replace(/\bEdit Case Description\b/g, '');
        s = s.replace(/\bEdit\b/g, '');
        s = s.replace(/\bHelp\b/g, '');
        s = s.replace(/\bOpen Link\b/g, '');
        s = s.replace(/\bPreview\b/g, '');
        return cleanLines(s);
    }
    function isUseful(s) {
        s = cleanLines(s);
        if (!s) return false;
        if (s === 'Case Description') return false;
        if (/^Edit\b/i.test(s)) return false;
        return s.length > 10;
    }
    // Locate exact Case Description label.
    const labelNodes = Array.from(document.querySelectorAll(
        '.test-id__field-label, .slds-form-element__label, label, span, div'
    ));
    let labelEl = null;
    for (const el of labelNodes) {
        const t = cleanFlat(
            el.textContent ||
            el.innerText ||
            el.getAttribute('title') ||
            el.getAttribute('aria-label') ||
            ''
        );
        if (t === 'Case Description') {
            labelEl = el;
            break;
        }
    }
    if (!labelEl) {
        return '';
    }
    const containers = [];
    // Salesforce field wrappers first.
    for (const selector of [
        'records-record-layout-item',
        'force-record-layout-item',
        '.slds-form-element',
        '.test-id__field',
        '[data-target-selection-name]'
    ]) {
        const c = labelEl.closest(selector);
        if (c && !containers.includes(c)) {
            containers.push(c);
        }
    }
    // Parent fallback.
    let node = labelEl;
    for (let i = 0; i < 12 && node; i++) {
        if (!containers.includes(node)) {
            containers.push(node);
        }
        node = node.parentElement;
    }
    const valueSelectors = [
        '.test-id__field-value',
        'span.test-id__field-value',
        '.slds-form-element__static',
        'lightning-formatted-rich-text',
        'lightning-formatted-text',
        '[data-output-element-id="output-field"]',
        '[slot="outputField"]',
        'span',
        'div'
    ];
    const stopLabels = [
        'Case Age',
        'Case Origin',
        'Case Type',
        'Case Source',
        'Issue Type',
        'Customer Preferred Language',
        'Case Owner',
        'Case Backup',
        'Status',
        'Next Customer Contact',
        'Profiling Reason',
        'Profiling Detail',
        'Data Impact',
        'Customer Temperature',
        'Customer Temperature Indicator',
        'Case Priority',
        'Environment',
        'Sub-Environment',
        'Sub Environment',
        'Contacts',
        'Asset and Account'
    ];
    let best = '';
    for (const container of containers) {
        // 1. Try direct field-value elements.
        for (const selector of valueSelectors) {
            const values = Array.from(container.querySelectorAll(selector));
            for (const v of values) {
                // Critical: textContent can include full hidden text.
                let candidate = stripNoise(v.textContent || v.innerText || '');
                if (isUseful(candidate) && candidate.length > best.length) {
                    best = candidate;
                }
            }
        }
        // 2. Fallback: whole container textContent, then cut at next field.
        let whole = stripNoise(container.textContent || container.innerText || '');
        if (whole.includes('Case Description')) {
            whole = whole.slice(whole.indexOf('Case Description') + 'Case Description'.length);
        }
        let cutAt = -1;
        for (const stop of stopLabels) {
            for (const marker of ['\n' + stop, ' ' + stop + ' ']) {
                const idx = whole.indexOf(marker);
                if (idx > 0 && (cutAt === -1 || idx < cutAt)) {
                    cutAt = idx;
                }
            }
        }
        if (cutAt > 0) {
            whole = whole.slice(0, cutAt);
        }
        whole = stripNoise(whole);
        if (isUseful(whole) && whole.length > best.length) {
            best = whole;
        }
    }
    return cleanLines(best);
    """
    try:
        return sf_tab.run_js(js) or ""
    except Exception:
        return ""

def merge_case_description_final(sf_tab, details):
    """
    Replace extracted case_description with full direct Case Description
    when the direct value is longer.
    """
    current = browser.clean_text(details.get("case_description"))
    # Try expanding first, then direct extract.
    expand_long_text_fields(sf_tab)
    full = extract_case_description_final(sf_tab)
    full_clean = clean_multiline_text(full)
    if full_clean and len(full_clean) > len(current):
        details["case_description"] = full_clean
    return details
# FINAL CASE DESCRIPTION FIX END

# ============================================================
# NEW: TARGETED CASE DESCRIPTION EXTRACTOR (v2 FIX)
# Uses data-field-name, records-record-layout-item, and shadow
# DOM so Salesforce Lightning components are covered.
# ============================================================

def extract_case_description_targeted(sf_tab):
    """
    v2 primary extractor — walks every field container and matches
    the 'Case Description' label before reading the value.
    Covers:
    1. records-record-layout-item / force-record-layout-item containers
    2. textarea.value  (React-controlled — must use .value not .textContent)
    3. lightning-formatted-rich-text / lightning-formatted-text
    4. Static/output-field spans
    5. Basic shadow-DOM pierce for LWC components
    6. data-field-name="Description" direct selector
    """
    js = r"""
    function cleanLines(s) {
        return String(s || '')
            .replace(/\u00a0/g, ' ')
            .replace(/\r/g, '')
            .replace(/[ \t]+/g, ' ')
            .replace(/\n[ \t]+/g, '\n')
            .replace(/\n{3,}/g, '\n\n')
            .trim();
    }
    function stripNoise(s) {
        s = cleanLines(s);
        s = s.replace(/^Case Description\s*/i, '');
        s = s.replace(/\bEdit Case Description\b/g, '');
        s = s.replace(/\bEdit\b/g, '');
        s = s.replace(/\bHelp\b/g, '');
        s = s.replace(/\bOpen Link\b/g, '');
        s = s.replace(/\bPreview\b/g, '');
        return cleanLines(s);
    }
    function isUseful(s) {
        s = (s || '').trim();
        if (!s || s === 'Case Description') return false;
        if (/^Edit\b/i.test(s)) return false;
        return s.length > 5;
    }
    function getLabelText(el) {
        return (el.textContent || el.innerText || '').replace(/\s+/g, ' ').trim();
    }
    // Helper: read all text from a container, stripping noise
    function readContainer(container) {
        // 1. textarea.value (React-controlled, most reliable)
        for (const ta of container.querySelectorAll('textarea')) {
            const v = stripNoise(ta.value || ta.textContent || ta.innerText || '');
            if (isUseful(v)) return v;
        }
        // 2. lightning-formatted-rich-text
        for (const rt of container.querySelectorAll('lightning-formatted-rich-text, lightning-formatted-text')) {
            const v = stripNoise(rt.textContent || rt.innerText || '');
            if (isUseful(v)) return v;
        }
        // 3. Standard Salesforce read-only value elements
        for (const sel of [
            '.test-id__field-value',
            '.slds-form-element__static',
            '[data-output-element-id="output-field"]',
            '[slot="outputField"]',
            '.slds-rich-text-area__content'
        ]) {
            for (const v of container.querySelectorAll(sel)) {
                const text = stripNoise(v.textContent || v.innerText || '');
                if (isUseful(text)) return text;
            }
        }
        return '';
    }
    // Strategy 1: Iterate all Salesforce field containers, match label text
    const containerSelectors = [
        'records-record-layout-item',
        'force-record-layout-item',
        '.slds-form-element',
        '.test-id__field',
        '[data-target-selection-name]'
    ];
    for (const sel of containerSelectors) {
        for (const container of document.querySelectorAll(sel)) {
            const labelEl = container.querySelector(
                '.test-id__field-label, .slds-form-element__label, label, ' +
                '[class*="label"], [class*="Label"]'
            );
            if (!labelEl) continue;
            if (getLabelText(labelEl) !== 'Case Description') continue;
            const val = readContainer(container);
            if (isUseful(val)) return val;
            // Fallback: whole container text minus label
            const whole = stripNoise(container.textContent || container.innerText || '');
            if (isUseful(whole)) return whole;
        }
    }
    // Strategy 2: data-field-name="Description" direct match
    for (const el of document.querySelectorAll('[data-field-name="Description"], [data-field-name="description"]')) {
        const val = readContainer(el);
        if (isUseful(val)) return val;
        const whole = stripNoise(el.textContent || el.innerText || '');
        if (isUseful(whole)) return whole;
    }
    // Strategy 3: Shallow shadow DOM pierce (one level only — avoids infinite loops)
    for (const host of document.querySelectorAll('*')) {
        if (!host.shadowRoot) continue;
        for (const sel of containerSelectors) {
            for (const container of host.shadowRoot.querySelectorAll(sel)) {
                const labelEl = container.querySelector(
                    '.test-id__field-label, .slds-form-element__label, label'
                );
                if (!labelEl) continue;
                if (getLabelText(labelEl) !== 'Case Description') continue;
                const val = readContainer(container);
                if (isUseful(val)) return val;
            }
        }
    }
    return '';
    """
    try:
        result = sf_tab.run_js(js) or ""
        result = result.strip()
        return result
    except Exception as e:
        print(f"extract_case_description_targeted error: {e}")
        return ""

def merge_case_description_all(sf_tab, details):
    """
    v2 master merge — runs all extraction strategies in order of reliability
    and keeps the longest, most complete case description found.
    Strategy order (best to worst):
      1. Targeted field-container extraction (data-field-name + label match)
      2. Textarea extraction (existing)
      3. Direct final extraction (existing)
      4. Final extraction (existing)
      5. Body-text parsing (existing)
    """
    current = browser.clean_text(details.get("case_description", ""))
    candidates = [current]
    # Expand first — wait 3 s for re-render (already fixed in expand_long_text_fields)
    expand_long_text_fields(sf_tab)
    # Strategy 1: NEW targeted extractor
    targeted = extract_case_description_targeted(sf_tab)
    targeted = clean_multiline_case_text(targeted)
    print(f"[v2] Targeted extraction chars: {len(targeted)}")
    if targeted:
        candidates.append(targeted)
    # Strategy 2–4: existing extractors
    for fn_name, fn in [
        ("textarea", extract_case_description_textarea),
        ("direct_final", extract_case_description_direct_final),
        ("final", extract_case_description_final),
    ]:
        try:
            val = fn(sf_tab)
            if val:
                val = clean_multiline_case_description(val) if fn_name == "textarea" else clean_multiline_text(val)
                print(f"[v2] {fn_name} extraction chars: {len(val)}")
                if val:
                    candidates.append(val)
        except Exception as e:
            print(f"[v2] {fn_name} error: {e}")
    # Keep the longest result
    best = max(candidates, key=len, default="")
    print(f"[v2] Best case description chars: {len(best)}")
    if best and len(best) > len(current):
        details["case_description"] = best
    return details
# FINAL DIRECT CASE DESCRIPTION START

def clean_multiline_case_text(value):
    """
    Preserve line breaks but clean noisy Salesforce whitespace.
    """
    if value is None:
        return ""
    value = str(value).replace("\r", "")
    lines = []
    for line in value.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()

def extract_case_description_direct_final(sf_tab):
    """
    Extract full Salesforce Case Description directly from the field container.
    This intentionally does NOT require the value node to be visible because
    Salesforce Lightning can store full long-text values in hidden/static spans.
    """
    js = r"""
    function cleanFlat(s) {
        return String(s || '').replace(/\s+/g, ' ').trim();
    }
    function cleanLines(s) {
        return String(s || '')
            .replace(/\u00a0/g, ' ')
            .replace(/\r/g, '')
            .replace(/[ \t]+/g, ' ')
            .replace(/\n[ \t]+/g, '\n')
            .replace(/\n{3,}/g, '\n\n')
            .trim();
    }
    function stripNoise(s) {
        s = cleanLines(s);
        s = s.replace(/^Case Description\s*/i, '');
        s = s.replace(/\bEdit Case Description\b/g, '');
        s = s.replace(/\bEdit\b/g, '');
        s = s.replace(/\bHelp\b/g, '');
        s = s.replace(/\bOpen Link\b/g, '');
        s = s.replace(/\bPreview\b/g, '');
        return cleanLines(s);
    }
    function isUseful(s) {
        s = cleanLines(s);
        if (!s) return false;
        if (s === 'Case Description') return false;
        if (/^Edit\b/i.test(s)) return false;
        return s.length > 5;
    }
    // 1. Textarea fallback. If Salesforce has an underlying textarea, this is best.
    const textareas = Array.from(document.querySelectorAll('textarea'));
    for (const ta of textareas) {
        const val = stripNoise(ta.value || ta.textContent || ta.innerText || '');
        if (isUseful(val)) {
            return val;
        }
    }
    // 2. Find exact Case Description label.
    const labelNodes = Array.from(document.querySelectorAll(
        '.test-id__field-label, .slds-form-element__label, label, span, div'
    ));
    let labelEl = null;
    for (const el of labelNodes) {
        const t = cleanFlat(
            el.textContent ||
            el.innerText ||
            el.getAttribute('title') ||
            el.getAttribute('aria-label') ||
            ''
        );
        if (t === 'Case Description') {
            labelEl = el;
            break;
        }
    }
    if (!labelEl) {
        return '';
    }
    const containers = [];
    // Prefer Salesforce field-level containers.
    for (const selector of [
        'records-record-layout-item',
        'force-record-layout-item',
        '.slds-form-element',
        '.test-id__field',
        '[data-target-selection-name]'
    ]) {
        const c = labelEl.closest(selector);
        if (c && !containers.includes(c)) {
            containers.push(c);
        }
    }
    // Add parents as fallback.
    let node = labelEl;
    for (let i = 0; i < 12 && node; i++) {
        if (!containers.includes(node)) {
            containers.push(node);
        }
        node = node.parentElement;
    }
    const valueSelectors = [
        '.test-id__field-value',
        'span.test-id__field-value',
        '.slds-form-element__static',
        'lightning-formatted-rich-text',
        'lightning-formatted-text',
        '[data-output-element-id="output-field"]',
        '[slot="outputField"]'
    ];
    const stopLabels = [
        'Case Age',
        'Case Origin',
        'Case Type',
        'Case Source',
        'Issue Type',
        'Customer Preferred Language',
        'Case Owner',
        'Case Backup',
        'Status',
        'Next Customer Contact',
        'Profiling Reason',
        'Profiling Detail',
        'Data Impact',
        'Customer Temperature',
        'Customer Temperature Indicator',
        'Case Priority',
        'Environment',
        'Sub-Environment',
        'Sub Environment',
        'Contacts',
        'Asset and Account'
    ];
    let best = '';
    for (const container of containers) {
        // 3. Direct field-value extraction. No visibility filtering.
        for (const selector of valueSelectors) {
            const values = Array.from(container.querySelectorAll(selector));
            for (const v of values) {
                const candidate = stripNoise(v.textContent || v.innerText || '');
                if (isUseful(candidate) && candidate.length > best.length) {
                    best = candidate;
                }
            }
        }
        // 4. Whole-container fallback, then cut at next field label.
        let whole = stripNoise(container.textContent || container.innerText || '');
        if (whole.includes('Case Description')) {
            whole = whole.slice(whole.indexOf('Case Description') + 'Case Description'.length);
        }
        let cutAt = -1;
        for (const stop of stopLabels) {
            for (const marker of ['\n' + stop, ' ' + stop + ' ']) {
                const idx = whole.indexOf(marker);
                if (idx > 0 && (cutAt === -1 || idx < cutAt)) {
                    cutAt = idx;
                }
            }
        }
        if (cutAt > 0) {
            whole = whole.slice(0, cutAt);
        }
        whole = stripNoise(whole);
        if (isUseful(whole) && whole.length > best.length) {
            best = whole;
        }
    }
    return cleanLines(best);
    """
    try:
        return sf_tab.run_js(js) or ""
    except Exception:
        return ""

def merge_case_description_direct_final(sf_tab, details):
    """
    Replace details['case_description'] if the direct extraction gets a longer value.
    """
    current = browser.clean_text(details.get("case_description"))
    expand_long_text_fields(sf_tab)
    full = extract_case_description_direct_final(sf_tab)
    full_clean = clean_multiline_case_text(full)
    print(f"Direct Case Description chars: {len(full_clean)}")
    if full_clean and len(full_clean) > len(current):
        details["case_description"] = full_clean
    return details
# FINAL DIRECT CASE DESCRIPTION END
# TEXTAREA CASE DESCRIPTION EXTRACT START

def clean_multiline_case_description(value):
    """
    Preserve line breaks from Salesforce long text fields while cleaning spacing.
    """
    if value is None:
        return ""
    value = str(value).replace("\r", "")
    lines = []
    for line in value.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()

def expand_long_text_fields(sf_tab):
    """
    Click visible Salesforce long-text expand controls if present.
    Safe no-op if none exist.
    """
    js = r"""
    let clicked = 0;
    function clean(s) {
        return String(s || '').replace(/\s+/g, ' ').trim().toLowerCase();
    }
    const terms = [
        'show more',
        'view more',
        'see more',
        'show more text',
        'expand'
    ];
    const candidates = Array.from(document.querySelectorAll('button, a, span'));
    for (const el of candidates) {
        const text = clean(
            el.innerText ||
            el.textContent ||
            el.getAttribute('title') ||
            el.getAttribute('aria-label') ||
            ''
        );
        if (!text) continue;
        if (terms.some(term => text === term || text.startsWith(term))) {
            try {
                el.click();
                clicked++;
            } catch (e) {}
        }
    }
    return clicked;
    """
    try:
        clicked = sf_tab.run_js(js) or 0
        if clicked:
            time.sleep(3.0)
        return clicked
    except Exception:
        return 0

def extract_case_description_textarea(sf_tab):
    """
    DrissionPage-safe direct extractor for Salesforce Case Description.
    Correct method:
    - Find exact Case Description label.
    - Use label[for] -> textarea.value if available.
    - Else find textarea inside the closest field container and read .value.
    - Else read hidden/static .test-id__field-value using textContent.
    """
    js = r"""
    function cleanLines(s) {
        return String(s || '')
            .replace(/\u00a0/g, ' ')
            .replace(/\r/g, '')
            .replace(/[ \t]+/g, ' ')
            .replace(/\n[ \t]+/g, '\n')
            .replace(/\n{3,}/g, '\n\n')
            .trim();
    }
    function cleanFlat(s) {
        return String(s || '').replace(/\s+/g, ' ').trim();
    }
    function stripNoise(s) {
        s = cleanLines(s);
        s = s.replace(/^Case Description\s*/i, '');
        s = s.replace(/\bEdit Case Description\b/g, '');
        s = s.replace(/\bEdit\b/g, '');
        s = s.replace(/\bHelp\b/g, '');
        s = s.replace(/\bOpen Link\b/g, '');
        s = s.replace(/\bPreview\b/g, '');
        return cleanLines(s);
    }
    function useful(s) {
        s = cleanLines(s);
        if (!s) return false;
        if (s === 'Case Description') return false;
        if (/^Edit\b/i.test(s)) return false;
        return s.length > 5;
    }
    // 1. Find exact Case Description label.
    const labelNodes = Array.from(document.querySelectorAll(
        'label, .test-id__field-label, .slds-form-element__label, span, div'
    ));
    let labelEl = null;
    for (const el of labelNodes) {
        const t = cleanFlat(
            el.textContent ||
            el.innerText ||
            el.getAttribute('title') ||
            el.getAttribute('aria-label') ||
            ''
        );
        if (t === 'Case Description') {
            labelEl = el;
            break;
        }
    }
    if (!labelEl) {
        return '';
    }
    // 2. Best path: label "for" attribute points to textarea/input.
    const forId = labelEl.getAttribute('for');
    if (forId) {
        const byFor = document.getElementById(forId);
        if (byFor) {
            const val = stripNoise(byFor.value || byFor.textContent || byFor.innerText || '');
            if (useful(val)) {
                return val;
            }
        }
    }
    // 3. Build candidate Salesforce field containers.
    const containers = [];
    for (const selector of [
        'records-record-layout-item',
        'force-record-layout-item',
        '.slds-form-element',
        '.test-id__field',
        '[data-target-selection-name]',
        '.textarea-container'
    ]) {
        const c = labelEl.closest(selector);
        if (c && !containers.includes(c)) {
            containers.push(c);
        }
    }
    let node = labelEl;
    for (let i = 0; i < 12 && node; i++) {
        if (!containers.includes(node)) {
            containers.push(node);
        }
        node = node.parentElement;
    }
    let best = '';
    for (const container of containers) {
        // 4. Textarea value. Critical: use .value, not .innerText.
        const textareas = Array.from(container.querySelectorAll('textarea'));
        for (const ta of textareas) {
            const candidate = stripNoise(ta.value || ta.textContent || ta.innerText || '');
            if (useful(candidate) && candidate.length > best.length) {
                best = candidate;
            }
        }
        // 5. Salesforce hidden/static value spans. Critical: textContent, no visibility filter.
        const values = Array.from(container.querySelectorAll(
            '.test-id__field-value, span.test-id__field-value, .slds-form-element__static, lightning-formatted-rich-text, lightning-formatted-text, [data-output-element-id="output-field"], [slot="outputField"]'
        ));
        for (const v of values) {
            const candidate = stripNoise(v.textContent || v.innerText || '');
            if (useful(candidate) && candidate.length > best.length) {
                best = candidate;
            }
        }
        // 6. Whole-container fallback, cut at next field labels.
        let whole = stripNoise(container.textContent || container.innerText || '');
        if (whole.includes('Case Description')) {
            whole = whole.slice(whole.indexOf('Case Description') + 'Case Description'.length);
        }
        const stopLabels = [
            'Case Age',
            'Case Origin',
            'Case Type',
            'Case Source',
            'Issue Type',
            'Customer Preferred Language',
            'Case Owner',
            'Case Backup',
            'Status',
            'Next Customer Contact',
            'Profiling Reason',
            'Profiling Detail',
            'Data Impact',
            'Customer Temperature',
            'Customer Temperature Indicator',
            'Case Priority',
            'Environment',
            'Sub-Environment',
            'Sub Environment',
            'Contacts',
            'Asset and Account'
        ];
        let cutAt = -1;
        for (const stop of stopLabels) {
            for (const marker of ['\n' + stop, ' ' + stop + ' ']) {
                const idx = whole.indexOf(marker);
                if (idx > 0 && (cutAt === -1 || idx < cutAt)) {
                    cutAt = idx;
                }
            }
        }
        if (cutAt > 0) {
            whole = whole.slice(0, cutAt);
        }
        whole = stripNoise(whole);
        if (useful(whole) && whole.length > best.length) {
            best = whole;
        }
    }
    return cleanLines(best);
    """
    try:
        return sf_tab.run_js(js) or ""
    except Exception:
        return ""

def merge_case_description_textarea(sf_tab, details):
    """
    Replace details['case_description'] with full textarea/static value when longer.
    """
    current = browser.clean_text(details.get("case_description"))
    expand_long_text_fields(sf_tab)
    extracted = extract_case_description_textarea(sf_tab)
    extracted = clean_multiline_case_description(extracted)
    print(f"Direct Case Description chars: {len(extracted)}")
    if extracted and len(extracted) > len(current):
        details["case_description"] = extracted
    return details
# TEXTAREA CASE DESCRIPTION EXTRACT END


