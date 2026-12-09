# Security Policy

## Reporting a vulnerability

Please do not publish bot tokens, database files, or exploitable vulnerabilities in public issues. Contact the repository owner privately through GitHub.

## Secrets and data

- Never commit `.env`, bot tokens, SQLite databases, server IDs that you consider private, or production logs.
- Rotate the Discord bot token immediately if it is exposed.
- Each guild's statistics are stored under its Discord guild ID in the shared database.
- The bot needs only the permissions documented in README.md; do not grant Administrator.
