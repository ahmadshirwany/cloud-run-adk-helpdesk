---
id: kb-10
title: "Fixing CSV Telemetry and Device Import Errors"
category: "data-ingestion"
tags: ["csv", "import", "utf-8", "iso-8601", "50mb", "duplicate-header"]
escalation_level: "tier-1"
---

# Fixing CSV Telemetry and Device Import Errors

Operators and Admins on NordicPulse Cloud (Free, Pro at €99/month or €990/year, and Enterprise) can bulk-upload device inventories and historical IoT telemetry via **Data → Import CSV**. Strict validation checks file encoding, timestamp format, size limits, and column header uniqueness before ingesting rows.

## Symptoms

The CSV importer rejects an upload immediately or halts partway through with validation errors such as `Unsupported character encoding (UTF-8 required)`, `Invalid timestamp format (expected ISO-8601)`, `File exceeds maximum allowed size of 50MB`, or `Duplicate column header detected`. Garbled non-ASCII device names (such as `Malmö` appearing as `Malm`) and unrecognized first columns like `ï»¿device_id` also indicate encoding errors.

## Step-by-Step Resolution

1. Enforce **UTF-8 encoding**: re-save the spreadsheet explicitly as plain **UTF-8 without BOM** (in Excel, avoid "CSV (Comma delimited)" which often writes Windows-1252/ANSI; use "CSV UTF-8" or convert via a text editor/script). Stripping the UTF-8 Byte Order Mark (`BOM`) prevents the importer from misreading the very first header.
2. Convert every timestamp column to **ISO-8601 timestamp format** with an explicit timezone indicator—for example `2026-12-21T14:30:00Z` (UTC) or `2026-12-21T16:30:00+02:00`. Locale-specific formats such as `21/12/2026 14:30` or `12-21-2026` are rejected.
3. Verify the file does not exceed the **max 50MB file size** per upload. If your export is larger than 50MB, split it into smaller chunks (keeping the header row on every chunk) or stream readings programmatically using the bulk API endpoint (`POST /v1/telemetry/batch`).
4. Check for **duplicate header errors**: header matching is case-insensitive and trims outer whitespace, so pairs like `sensor_id` and `Sensor_ID`, or `temp` and `temp `, fail validation. Ensure every column name in row 1 is unique and uses standard comma delimiters (not European semicolon `;` delimiters).
5. Upload the cleaned CSV under **Data → Import CSV**, review the 10-row dry-run preview confirming parsed columns and UTC timestamps, and start the import job.

## Common Edge Cases

Microsoft Excel on Nordic/European Windows locales frequently exports CSV files using semicolons (`;`) as delimiters and decimal commas (`21,5` instead of `21.5`), which causes columns to collapse into a single header or fail numeric parsing. Additionally, blank trailing columns created by stray spaces in Excel headers can trigger duplicate header errors when two empty headers exist at the end of row 1. Remember that **Viewer** accounts cannot access CSV imports—at least the **Operator** role is required.

## When to Escalate to Tier 2

Escalate to **Data Platform Tier 2** (`data-tier2`) if a properly formatted UTF-8 (no BOM), ISO-8601 CSV under **50MB** with unique headers fails with an unhandled HTTP `500` internal parser error, if a partial import leaves corrupted or orphaned device records requiring database cleanup, or if an Enterprise customer requires a managed one-time historical backfill larger than 50MB.
