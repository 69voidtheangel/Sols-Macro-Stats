# Sol's Macro Stats

A Discord bot that tracks all-time Sol's RNG biome detections from webhook embeds in channels configured by each Discord server.

> Unofficial community project. Not affiliated with ANY macros in the sols rng macroing community.

## Invite the bot

**[Add Sol's Macro Stats to your Discord server](https://discord.com/oauth2/authorize?client_id=1580283839312433254&scope=bot%20applications.commands&permissions=93184)**

The invite installs the shared Discord application; it does not host the bot process.

### 24/7 availability while the maintainer's PC is on

Until a hosted server is set up, the shared bot is intended to run continuously from the maintainer's Windows PC. **It should be available around the clock whenever that PC is powered on, connected to the internet, and the Sol's Macro Stats EXE is running.**

For reliable operation:

- Start the EXE after turning on or restarting the PC.
- Leave its console window open; closing it stops the bot.
- Prevent Windows from going to sleep while you want the bot online. A locked screen is fine; sleep, shutdown, restart, or loss of internet will disconnect it.
- If the bot disconnects or the PC restarts, launch the EXE again. The bot reconnects to Discord and uses its persistent database/checkpoints to resume monitoring.
- The bot cannot collect new webhook messages while it is offline. Its catch-up feature can scan messages posted during downtime when the bot comes back, provided it still has permission to view the source channel and read message history.

This is a temporary self-hosting arrangement, not independent cloud hosting: availability depends on the maintainer's PC, power, internet connection, and the bot process staying running. A hosted server will be the next step for availability that does not depend on the PC.

Each server has its own monitored channels, biome registry, detections, overrides, and statistics, separated by Discord server ID.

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

The bundled registry has 28 entries: 11 Regular, 5 Rare, 5 Limited, 5 Collaboration, and 2 Event biomes. See [config/biomes.json](config/biomes.json).

## Use the shared bot

1. Invite it using the link above.
2. In each macro webhook source channel, give the bot **View Channel** and **Read Message History**.
3. Run `/channel add` and select each source channel. The bot begins watching new messages; it does not import old history automatically.
4. To import older messages, run `/channel scan` for each monitored source channel.
5. Create a statistics channel. Deny **Send Messages** to `@everyone`; allow the bot **View Channel**, **Read Message History**, **Send Messages**, **Embed Links**, and **Manage Messages**.
6. Run `/stats set-channel` and select the statistics channel.

The bot automatically updates the statistics message as webhook detections arrive. Use `/stats show` for a private snapshot and `/stats refresh` to force an update.

### Slash commands

| Command | Purpose |
|---|---|
| `/channel add` | Start monitoring a source channel |
| `/channel remove` | Stop monitoring a channel; previously recorded statistics remain |
| `/channel list` | List monitored channels |
| `/channel scan` | Import existing webhook embed history from a monitored channel |
| `/stats set-channel` | Choose the statistics output channel |
| `/stats show` | Show a private statistics snapshot |
| `/stats refresh` | Refresh the public statistics embed |
| `/biome list` | List registered biomes |
| `/biome register` | Add a biome and optional comma-separated aliases |
| `/biome add-alias` | Add aliases to an existing biome |
| `/biome override` | Set a displayed all-time count without deleting automatic detections |
| `/biome clear-override` | Remove a manual count override |
| `/biome unknown` | Review recent unmatched webhook embeds |

Configuration commands require **Manage Server**. The bot does not need Administrator, Manage Webhooks, or Manage Channels.

## Source code and self-hosting

Use GitHub's **Code → Download ZIP** button or clone this repository:

```powershell
git clone https://github.com/69voidtheangel/Sols-Macro-Stats.git
cd Sols-Macro-Stats
```

People who self-host must create their own Discord application and use their own bot token. Never share the maintainer's token or `.env` file. If you only want to use the shared public bot, invite it instead; you do not need to run a separate copy.

### Windows 11 setup

1. Install Python 3.11+ from <https://www.python.org/downloads/windows/> and enable **Add python.exe to PATH**.
2. Open PowerShell in the cloned/extracted project directory.
3. Run `./setup.ps1`.
4. Edit `.env` and set `DISCORD_TOKEN` to your own bot token.
5. In Developer Portal → Bot → Privileged Gateway Intents, enable **Message Content Intent**.
6. Run `./start.ps1` and keep the process running.

The bot registers its slash commands on startup. Set `DEV_GUILD_ID` in `.env` to a test server ID for faster guild-only command sync during development; leave it blank for global sync.

### Docker

Create a local `.env` from `.env.example`, set your token, then run:

```powershell
docker compose up -d --build
```

The Compose file stores the SQLite database in a persistent Docker volume.

### Build a Windows executable

On Windows with Python installed, run:

```powershell
./build-windows.ps1
```

The executable is created in `dist/SolsMacroStats.exe`. The GitHub Actions workflow can also build it when manually dispatched or when a `v*` tag is pushed.

## Required Discord configuration

OAuth2 scopes: `bot`, `applications.commands`.

Bot permissions: View Channels, Read Message History, Send Messages, Embed Links, and Manage Messages. Message Content Intent is required because Discord treats embed text as message content. Presence Intent and Server Members Intent are not required.

## Security and licensing

- Never commit `.env`, SQLite databases, bot tokens, or private configuration.
- If a token is exposed, reset it in Discord Developer Portal immediately.
- See [SECURITY.md](SECURITY.md) for reporting guidance.
- No open-source license has been selected. Public visibility alone does not grant redistribution rights; ask the maintainer before redistributing modified copies.
