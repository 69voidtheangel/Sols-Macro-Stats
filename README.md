# Sol's Macro Stats

A Discord bot that tracks all-time Sol's RNG biome detections from webhook embeds in channels configured by each Discord server.

> Unofficial community project. Not affiliated with Roblox, Sol's RNG, Discord, or Ado.

## Invite the bot

**[Add Sol's Macro Stats to your Discord server](https://discord.com/oauth2/authorize?client_id=1580283839312433254&scope=bot%20applications.commands&permissions=93184)**

The invite installs the shared Discord application; it does not host the bot process. The maintainer must keep one instance running on an always-on PC or hosted server. Each server has its own monitored channels, biome registry, detections, overrides, and statistics, separated by Discord server ID.

## Features

- Monitor multiple source channels per server.
- Parse webhook embed titles, descriptions, author names, footers, and fields.
- Ignore an entire message if `ended` appears anywhere in its embed text (case-insensitive).
- Count each recognized biome once per Discord message; reconcile edited messages.
- Persist detections and per-channel checkpoints in SQLite, with catch-up after downtime.
- Automatically update a statistics embed.
- Manual count overrides, biome registration, aliases, and unmatched-embed review.
- Optional read-only statistics channel with cleanup fallback.
- Per-server data isolation in one shared bot process.

## Biome registry

The source bundle includes 28 entries: 11 Regular, 5 Rare, 5 Limited, 5 Collaboration, and 2 Event biomes. See `config/biomes.json` in the source bundle.

## Use the shared bot

1. Invite it using the link above.
2. Give it View Channel and Read Message History in each macro webhook source channel.
3. Run `/channel add` for each source channel.
4. Create a statistics channel. Deny Send Messages to `@everyone`; allow the bot View Channel, Read Message History, Send Messages, Embed Links, and Manage Messages.
5. Run `/stats set-channel` and select the statistics channel.
6. Use `/stats show` and `/stats refresh` to check the display.

Configuration commands require **Manage Server**. The bot does not need Administrator, Manage Webhooks, or Manage Channels.

## Source code and self-hosting

Download **[SolsMacroStats-Source.zip](SolsMacroStats-Source.zip)** for the complete Python project, tests, PowerShell setup scripts, Docker files, and GitHub Actions workflows.

People who self-host must create their own Discord application and use their own bot token. Never share the maintainer's token or `.env` file.

### Windows 11 setup

1. Install Python 3.11+ from <https://www.python.org/downloads/windows/> and enable **Add python.exe to PATH**.
2. Extract the source bundle and open PowerShell in the `SolsMacroStats` folder.
3. Run `./setup.ps1`.
4. Edit `.env` and set `DISCORD_TOKEN` to your own bot token.
5. Enable **Message Content Intent** under Developer Portal → Bot → Privileged Gateway Intents.
6. Run `./start.ps1` and keep the process running.

For shared public use, the maintainer runs one instance continuously; people who invite the shared application do not run a copy. Do not run multiple instances with the same token simultaneously.

## Required Discord configuration

OAuth2 scopes: `bot`, `applications.commands`.

Bot permissions: View Channels, Read Message History, Send Messages, Embed Links, and Manage Messages. Message Content Intent is required because Discord treats embed text as message content. Presence Intent and Server Members Intent are not required.

## Security and licensing

- Never commit `.env`, SQLite databases, bot tokens, or private configuration.
- If a token is exposed, reset it in Discord Developer Portal immediately.
- See [SECURITY.md](SolsMacroStats-Source.zip) in the source bundle for reporting guidance.
- No open-source license has been selected. Public visibility alone does not grant redistribution rights; ask the maintainer before redistributing modified copies.
