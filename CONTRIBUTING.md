# Contributing

Thank you for your interest. Reports about problems and contributions of code are welcome, above all from Windows, Linux and Macs with an Apple processor.

The project has the [MIT license](LICENSE). By contributing, you agree that your contribution has the same license.

## Never include real financial data

Not in code, tests, pictures or issues. Use the [demo](docs/USER_GUIDE.md#21-the-demo) to show a problem. Test files contain invented data, and their names begin with `fictional_`. A check before each commit refuses databases, backups, Quicken files, bank statements, keys, and the path of your home folder.

You can also write names that must never appear, one in each line, into a file `.private-words` in the project folder. Git ignores this file, and the check refuses every commit that contains one of them.

## Before you start

- Read [ARCHITECTURE.md](docs/ARCHITECTURE.md), and [ACCOUNTING_RULES.md](docs/ACCOUNTING_RULES.md) if your change touches a calculation.
- For anything larger than a correction, open an issue first and describe the problem.
- These are outside the goals of the project: cloud services, accounts and logins, subscriptions, tracking, and access from other computers.
- Report a security problem [privately](docs/SECURITY.md#7-reporting-a-problem).

## Making a change

1. Set up the project: [DEVELOPMENT.md](docs/DEVELOPMENT.md).
2. Create a branch from `main`.
3. Write a test that fails without your change.
4. Keep macOS and Windows equal. Code that depends on the operating system belongs in `pfm.system`.
5. Update the documents and `CHANGELOG.md`.
6. Run all checks. One command does it: [DEVELOPMENT.md, section 3](docs/DEVELOPMENT.md#3-tests-and-checks).

In your description, say on which operating system you tested. "Expected to work" is a perfectly good answer, as long as it is not called tested.

## Style

- Python: Ruff formats the code, and mypy checks the types strictly.
- TypeScript: strict mode. Never use `number` for an amount of money.
- Money: read the rules in [DATABASE_SCHEMA.md, section 4](docs/DATABASE_SCHEMA.md#4-exact-numbers-in-sqlite).
- Text on screen: short, plain English that says what happened and what to do.
