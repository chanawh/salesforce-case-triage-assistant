"""
Entry point: connects to your already-running Chrome session, opens the
Salesforce case list, asks for a case number, extracts every field for
that case, builds the AI triage prompt, and pastes it into Slack.

Run with: python -m triage_assistant
"""
import re

from . import browser
from . import case_extraction
from . import salesforce_navigation
from . import slack_integration


def main():
    browser_page = browser.connect_to_open_chrome()
    sf_tab = browser_page

    salesforce_navigation.open_cases_list(sf_tab)

    print("\nNow enter the case number you want to open.")
    case_number = input("Enter case number, example 12345678: ").strip()
    if not re.fullmatch(r"\d{8,10}", case_number):
        print("Invalid case number. Expected 8 to 10 digits.")
        return

    opened = salesforce_navigation.open_case_by_number(sf_tab, case_number)
    if not opened:
        print(f"\nFailed to open case {case_number}.")
        print("Browser left open.")
        return

    details = case_extraction.extract_case_details(sf_tab, case_number)
    # Unified case description extraction: tries every strategy
    # (targeted DOM search, textarea, direct rich-text, body-text fallback)
    # and keeps whichever result came back most complete.
    details = case_extraction.merge_case_description_all(sf_tab, details)
    details = case_extraction.clean_salesforce_extracted_details(details)

    if not case_extraction.validate_extracted_case_matches(details, case_number):
        return

    print("\nExtracted Case Details")
    print("=" * 100)
    print(f"Case Number Entered: {details['case_number_entered']}")
    print(f"Case URL: {details['case_url']}")
    print(f"Case Title: {details['case_title']}")
    print(f"Case Description: {details['case_description']}")
    print(f"Case Age: {details['case_age']}")
    print(f"Case Origin: {details['case_origin']}")
    print(f"Case Type: {details['case_type']}")
    print(f"Case Source: {details['case_source']}")
    print(f"Next Customer Contact: {details['next_customer_contact']}")
    print(f"Profiling Reason: {details['profiling_reason']}")
    print(f"Profiling Detail: {details['profiling_detail']}")
    print(f"Data Impact: {details['data_impact']}")
    print(f"Customer Temperature: {details['customer_temperature']}")
    print(f"Case Priority: {details['case_priority']}")
    print("=" * 100)

    slack_integration.send_case_details_to_slackbot(browser_page, details)
    print("\nDone. Browser left open.")


if __name__ == "__main__":
    main()
