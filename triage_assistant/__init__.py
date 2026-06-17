"""
Salesforce Case Triage Assistant

A browser-automation tool that extracts every relevant field from a
Salesforce support case and hands it to an LLM-backed Slack bot to
generate a structured triage report.

Modules:
    config               Environment-driven settings and field labels
    browser               Generic Chrome/CDP helpers
    salesforce_navigation Opening the case list and finding a case
    case_extraction       Multi-strategy field/description extraction
    prompt_builder         Builds the AI triage prompt from extracted fields
    slack_integration     Slack sign-in, composer, and snippet automation
    main                  Orchestrates the end-to-end workflow
"""
