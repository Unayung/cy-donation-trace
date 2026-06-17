---
name: cy-donation-trace
description: "Trace corporate networks and political donations in Taiwan. Identifies company board members, representatives, and juristic delegates using GCIS open-data APIs, then cross-references them against the Control Yuan (監察院) political donations API."
version: 1.0.0
author: Unayung
license: MIT
metadata:
  hermes:
    tags: [taiwan, company-trace, political-donations, gcis, control-yuan, open-data]
---

# cy-donation-trace (Taiwan Corporate & Political Donation Tracing)

Use this skill when you need to research a Taiwanese company's network, its representative, board members (董監事), corporate parent/child entities, and their political donation records.

## Trigger Conditions
- When the user asks to "trace", "investigate", or "audit" a Taiwanese company (e.g., "查一下 XX 公司的政治獻金", "這個人有捐贈過政治獻金嗎？").
- When searching for connections between Taiwanese corporations and political figures, candidates, or parties.
- When doing domain reconnaissance or investigative journalism on Taiwanese business networks.

## How it works
This skill utilizes the standard Python script `cy_trace.py` which interacts directly with public open-data APIs of Taiwan:
1. **GCIS (經濟部商業發展署商工登記) Open-data APIs**:
   - For company search: `https://data.gcis.nat.gov.tw/od/data/api/6BBA2268-1367-4B42-9CCA-BC17499EBE8C`
   - For board members search: `https://data.gcis.nat.gov.tw/od/data/api/4E5F7653-1B91-4DDC-99D5-468530FAE396`
2. **Control Yuan (監察院政治獻金公開查閱平臺) API**:
   - `https://ardata.cy.gov.tw/api/v1/search`

## Usage Commands

Run the trace script directly using python:
```bash
# Basic trace by company name (outputs sample of donations)
python3 cy_trace.py "公司名稱"

# Full trace (retrieves all matching donation records, not just a sample)
python3 cy_trace.py "公司名稱" --full

# Direct trace by tax ID (統一編號)
python3 cy_trace.py --uno 53133113

# Specify a specific tax ID if there are multiple companies with similar names
python3 cy_trace.py "公司名稱" --pick 統編

# Export full results to JSON for programmatic downstream analysis
python3 cy_trace.py "公司名稱" --full --json output.json
```

## Key Indicators & Matching Logics

*   **Company Donor (`✓統編相符`)**: Company donation records carry a `donorIdentifier` (tax ID). These matches are **100% verified exact hits**.
*   **Individual Donor**: Individual donation records only carry a masked ID card number (e.g., `A12***3456`).
    *   **Same County/City (`★戶籍同縣市`)**: The script decodes the first letter of the masked ID card to get the registered county of residency. If it matches the registered address of the target company, it is marked as a high-probability/highly likely match.
    *   **Different County/City (`⚠戶籍縣市`)**: If the county of residency does not match, it is flagged as a likely homonym (same name but different person) warning.
    *   *Always caution the user that individual name-matches without exact IDs are leads, not definite proof.*

## Pitfalls & Best Practices
1. **GCIS SSL Issues**: The GCIS nat.gov.tw API often uses non-standard SSL certificate chains which cause Python's strict SSL verification to fail. The script handles this by bypassing SSL verification for GCIS endpoints only, while maintaining standard strict validation for other endpoints.
2. **Usage constraints**: Control Yuan ardata specifies that the data must **not** be used for commercial credit checks (徵信), advertising, or malicious profiling. Keep its use academic, journalistic, or for personal investigative research.
