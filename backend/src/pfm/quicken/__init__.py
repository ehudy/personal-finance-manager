"""Importing the files that Quicken exports: docs/MIGRATION_GUIDE.md.

`qif` divides a file into records, `values` reads dates and numbers, `content` says what the records mean, `matching`
finds the two sides of a transfer, `plan` compares everything with what is there, `writing` saves it through the
accounting engine, and `report` compares the result with the files. `service` is what the API uses.
"""
