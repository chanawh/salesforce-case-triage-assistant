"""
Configuration for the Salesforce Case Triage Assistant.

All environment-specific values (Salesforce instance URL, Slack workspace,
etc.) are read from environment variables so this project can be pointed
at any org without editing source code. Copy .env.example to .env (or
export these in your shell) and fill in your own values.
"""
import os

CASES_URL = os.environ.get(
    "SF_CASES_LIST_URL",
    "https://your-instance.salesforce.com/500/o",
)

SLACKBOT_URL = os.environ.get(
    "SLACKBOT_URL",
    "https://your-workspace.slack.com/app_redirect?app=slackbot",
)

SLACK_WORKSPACE_DOMAIN = os.environ.get("SLACK_WORKSPACE_DOMAIN", "your-workspace.slack.com")
SLACK_WORKSPACE_URLS = [
    SLACK_WORKSPACE_DOMAIN,
    f"https://{SLACK_WORKSPACE_DOMAIN}",
    SLACK_WORKSPACE_DOMAIN.split(".")[0],
]

# Optional: if your corporate SSO/identity provider redirects through a
# domain that should NOT be mistaken for "Salesforce has loaded", set
# SSO_REDIRECT_DOMAIN in your environment.
SSO_REDIRECT_DOMAIN = os.environ.get("SSO_REDIRECT_DOMAIN", "")

DEBUG_TXT = "case_details_debug_body.txt"

# False = paste the generated prompt into the Slackbot composer only.
# True  = paste AND click Send automatically.
SEND_TO_SLACKBOT = False

# Every Salesforce field label the extractor will look for, grouped by
# category. Add to this list to pull additional fields from your own org's
# case layout — no other code changes needed.
DETAIL_LABELS = [
    # Core problem / customer wording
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
    # Case identity / timing / status
    "Case Age",
    "Case Origin",
    "Case Type",
    "Case Source",
    "Issue Type",
    "Status",
    "Status Reason",
    "Next Customer Contact",
    "External SR Number",
    "Legacy SR",
    # Account / customer
    "Account Name",
    "Account",
    "Account Type",
    "Customer",
    "Customer Name",
    "Location Name",
    "Location ID",
    # Asset / product / version
    "Asset",
    "Asset Name",
    "Asset Serial Number",
    "Serial Number",
    "Service Tag",
    "Install Base",
    "Product",
    "Product Family",
    "Product Model",
    "Software Version",
    "Platform Version",
    "Current Version",
    "Target Version",
    "Firmware/BIOS",
    # Priority / impact
    "Case Priority",
    "Priority",
    "Severity",
    "Customer Temperature",
    "Customer Temperature Indicator",
    "Data Impact",
    "Customer Impact",
    "Business Impact",
    "DU/DL",
    "Data Unavailable",
    "Data Loss",
    # Profiling / routing
    "Profiling Reason",
    "Profiling Detail",
    "Business Hours",
    # Environment / changes
    "Environment",
    "Sub-Environment",
    "Sub Environment",
    "Recent Changes",
    # Escalation / intervention
    "Escalated",
    "Intervention",
    "Proactive Awareness",
]
