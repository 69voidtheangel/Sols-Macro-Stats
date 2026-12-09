from __future__ import annotations

import asyncio
import os
import shutil
import sys
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

from core.parser import extract_embed_text, find_biomes
from database.db import Database

FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
APP_ROOT = (
    Path(os.environ.get("LOCALAPPDATA", Path.home())) / "SolsMacroStats" / "app"
    if FROZEN else Path(__file__).resolve().parents[1]
)
APP_ROOT.mkdir(parents=True, exist_ok=True)
ENV_PATH = APP_ROOT / ".env"
if not ENV_PATH.exists() and (RESOURCE_ROOT / ".env.example").exists():
    shutil.copy2(RESOURCE_ROOT / ".env.example", ENV_PATH)
load_dotenv(ENV_PATH)

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
DEV_GUILD_ID = os.getenv("DEV_GUILD_ID", "").strip()
_db_setting = Path(os.getenv("DATABASE_PATH", "data/sols_macro_stats.sqlite3"))
DATABASE_PATH = _db_setting if _db_setting.is_absolute() else APP_ROOT / _db_setting
REGISTRY_PATH = RESOURCE_ROOT / "config" / "biomes.json"


class SolsMacroStatsBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.messages = True
        intents.message_content = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)
        self.db = Database(DATABASE_PATH, REGISTRY_PATH)
        self.refresh_tasks: dict[int, asyncio.Task] = {}
        self._startup_complete = False
        self._catchup_lock = asyncio.Lock()

    async def setup_hook(self) -> None:
        self.tree.add_command(ChannelGroup(self))
        self.tree.add_command(StatsGroup(self))
        self.tree.add_command(BiomeGroup(self))

    async def on_ready(self) -> None:
        for guild in self.guilds:
            self.db.seed_guild(guild.id)
        await self.catch_up_monitored_channels()
        if not self._startup_complete:
            if DEV_GUILD_ID.isdigit():
                guild = discord.Object(id=int(DEV_GUILD_ID))
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)
                print(f"Synced {len(synced)} slash commands to test server {DEV_GUILD_ID}.")
            else:
                synced = await self.tree.sync()
                print(f"Synced {len(synced)} global slash commands.")
            self._startup_complete = True
        print(f"Logged in as {self.user} (ID: {self.user.id if self.user else 'unknown'})")
        print(f"Connected to {len(self.guilds)} server(s).")

    async def on_guild_join(self, guild: discord.Guild) -> None:
        self.db.seed_guild(guild.id)

    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None:
            return
        guild_id = message.guild.id
        stats_channel_id, _ = self.db.get_stats_target(guild_id)

        # Backstop only: also deny Send Messages to @everyone in the stats channel.
        if (stats_channel_id == message.channel.id and message.webhook_id is None
                and not message.author.bot):
            try:
                await message.delete()
            except (discord.Forbidden, discord.NotFound, discord.HTTPException) as exc:
                print(f"Could not clean stats channel message: {exc}")
            return

        if not self.db.is_monitored(guild_id, message.channel.id):
            return
        if message.webhook_id is not None and message.embeds:
            await self.process_webhook_message(message)
        self.db.set_checkpoint(guild_id, message.channel.id, message.id)

    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if (after.guild is None or after.webhook_id is None
                or not self.db.is_monitored(after.guild.id, after.channel.id)):
            return
        # Reconcile the existing message record; an edit can also remove the biome.
        await self.process_webhook_message(after)

    async def process_webhook_message(self, message: discord.Message) -> int:
        if message.guild is None or message.webhook_id is None:
            return 0
        text = extract_embed_text(message.embeds)
        matches = find_biomes(text, self.db.get_biomes(message.guild.id))
        self.db.record_webhook_message(
            message.guild.id, message.channel.id, message.id,
            message.webhook_id, text, matches
        )
        if matches:
            self.schedule_stats_refresh(message.guild.id)
        elif text.strip() and "ended" not in text.casefold():
            print(f"Unmatched webhook embed saved: guild={message.guild.id}, channel={message.channel.id}, message={message.id}")
        return len(matches)

    def reprocess_registered_biomes(self, guild_id: int) -> int:
        biomes = self.db.get_biomes(guild_id)
        recovered = 0
        rows = self.db.get_all_processed_messages(guild_id)
        for row in rows:
            matches = find_biomes(row["embed_text"], biomes)
            self.db.record_webhook_message(
                guild_id, row["channel_id"], row["message_id"],
                row["webhook_id"], row["embed_text"], matches
            )
            recovered += len(matches)
        if rows:
            self.schedule_stats_refresh(guild_id)
        return recovered

    async def scan_channel_history(self, channel: discord.TextChannel) -> tuple[int, int]:
        scanned = matches_found = 0
        async for message in channel.history(limit=None, oldest_first=True):
            if message.webhook_id is not None and message.embeds:
                matches_found += await self.process_webhook_message(message)
            self.db.set_checkpoint(channel.guild.id, channel.id, message.id)
            scanned += 1
        if matches_found:
            self.schedule_stats_refresh(channel.guild.id)
        return scanned, matches_found

    async def catch_up_monitored_channels(self) -> None:
        async with self._catchup_lock:
            for guild in self.guilds:
                for row in self.db.list_channels(guild.id):
                    if not row["active"]:
                        continue
                    channel = guild.get_channel(row["channel_id"])
                    if not isinstance(channel, discord.TextChannel):
                        try:
                            fetched = await self.fetch_channel(row["channel_id"])
                            channel = fetched if isinstance(fetched, discord.TextChannel) else None
                        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                            channel = None
                    if channel is None:
                        continue
                    checkpoint = self.db.get_checkpoint(guild.id, channel.id)
                    if checkpoint is None:
                        if channel.last_message_id:
                            self.db.set_checkpoint(guild.id, channel.id, channel.last_message_id)
                        continue
                    try:
                        missed = 0
                        async for message in channel.history(
                            after=discord.Object(id=checkpoint), limit=None, oldest_first=True
                        ):
                            if message.webhook_id is not None and message.embeds:
                                await self.process_webhook_message(message)
                            self.db.set_checkpoint(guild.id, channel.id, message.id)
                            missed += 1
                        if missed:
                            print(f"Caught up {missed} message(s) in #{channel.name}.")
                    except (discord.Forbidden, discord.HTTPException) as exc:
                        print(f"Could not catch up #{channel.name}: {exc}")

    def schedule_stats_refresh(self, guild_id: int) -> None:
        old_task = self.refresh_tasks.get(guild_id)
        if old_task and not old_task.done():
            old_task.cancel()

        async def delayed_refresh() -> None:
            try:
                await asyncio.sleep(2.5)
                await self.publish_stats(guild_id)
            except asyncio.CancelledError:
                pass
            finally:
                if self.refresh_tasks.get(guild_id) is asyncio.current_task():
                    self.refresh_tasks.pop(guild_id, None)

        self.refresh_tasks[guild_id] = asyncio.create_task(delayed_refresh())

    def build_stats_embed(self, guild_id: int) -> discord.Embed:
        stats = self.db.get_statistics(guild_id)
        total = sum(item["display_count"] for item in stats)
        embed = discord.Embed(
            title="Sol's Macro Stats",
            description=(
                f"**All-time webhook detections:** @{BT}@{total:,}@{BT}@\n"
                f"**Biomes recorded:** @{BT}@{len(stats)}@{BT}@\n\n"
                "Counts are collected from configured webhook channels."
            ),
            color=discord.Color.from_rgb(151, 103, 255),
        )
        for category in ["Regular", "Rare", "Limited", "Collaboration", "Event", "Other"]:
            entries = [item for item in stats if item["category"] == category]
            if not entries:
                continue
            lines = [
                f"**{discord.utils.escape_markdown(item['name'])}** — @{BT}@{item['display_count']:,}@{BT}@"
                + ("  *(manual override)*" if item["is_overridden"] else "")
                for item in entries
            ]
            chunk = ""
            part = 1
            for line in lines:
                candidate = f"{chunk}\n{line}" if chunk else line
                if len(candidate) > 1000:
                    embed.add_field(name=category if part == 1 else f"{category} (continued)",
                                    value=chunk, inline=False)
                    chunk, part = line, part + 1
                else:
                    chunk = candidate
            if chunk:
                embed.add_field(name=category if part == 1 else f"{category} (continued)",
                                value=chunk, inline=False)
        if not stats:
            embed.add_field(
                name="No biomes recorded yet",
                value="Add a macro webhook channel with `/channel add` and detections will appear here automatically.",
                inline=False,
            )
        embed.set_footer(text="Sol's Macro Stats • Automatically updated")
        return embed

    async def publish_stats(self, guild_id: int) -> discord.Message | None:
        channel_id, message_id = self.db.get_stats_target(guild_id)
        if channel_id is None:
            return None
        channel = self.get_channel(channel_id)
        if channel is None:
            try:
                channel = await self.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
                print(f"Cannot access configured stats channel {channel_id}: {exc}")
                return None
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return None
        embed = self.build_stats_embed(guild_id)
        if message_id:
            try:
                existing = await channel.fetch_message(message_id)
                await existing.edit(embed=embed)
                return existing
            except discord.NotFound:
                pass
            except (discord.Forbidden, discord.HTTPException) as exc:
                print(f"Could not edit stats message: {exc}")
                return None
        try:
            sent = await channel.send(embed=embed)
        except (discord.Forbidden, discord.HTTPException) as exc:
            print(f"Could not post stats embed: {exc}")
            return None
        self.db.set_stats_message(guild_id, sent.id)
        return sent


class ChannelGroup(app_commands.Group):
    def __init__(self, bot: SolsMacroStatsBot) -> None:
        super().__init__(name="channel", description="Manage channels monitored for macro webhook embeds")
        self.bot = bot

    @app_commands.command(name="add", description="Start monitoring webhook embeds in a channel")
    @app_commands.describe(channel="Text channel containing Sol's RNG macro webhook embeds")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def add(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        member = interaction.guild.me if interaction.guild else None
        perms = channel.permissions_for(member) if member else None
        if not perms or not perms.view_channel or not perms.read_message_history:
            await interaction.response.send_message(
                "I need **View Channel** and **Read Message History** in that channel first.",
                ephemeral=True,
            )
            return
        self.bot.db.seed_guild(interaction.guild_id)
        self.bot.db.add_channel(interaction.guild_id, channel.id, interaction.user.id, channel.last_message_id)
        await interaction.response.send_message(
            f"Now monitoring webhook embeds in {channel.mention}. New messages will be processed automatically.",
            ephemeral=True,
        )

    @app_commands.command(name="remove", description="Stop monitoring a channel")
    @app_commands.describe(channel="Channel to stop monitoring")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def remove(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        removed = self.bot.db.remove_channel(interaction.guild_id, channel.id)
        msg = (f"Stopped monitoring {channel.mention}. Existing statistics were kept."
               if removed else f"{channel.mention} was not in the monitoring list.")
        await interaction.response.send_message(msg, ephemeral=True)

    @app_commands.command(name="scan", description="Import older webhook embeds from a monitored channel")
    @app_commands.describe(channel="Monitored channel whose previous messages should be imported")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def scan(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        if not self.bot.db.is_monitored(interaction.guild_id, channel.id):
            await interaction.response.send_message(
                f"Add {channel.mention} first with `/channel add`, then run `/channel scan`.",
                ephemeral=True,
            )
            return
        member = interaction.guild.me if interaction.guild else None
        perms = channel.permissions_for(member) if member else None
        if not perms or not perms.read_message_history:
            await interaction.response.send_message(
                "I need **Read Message History** in that channel to scan it.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            scanned, matches = await self.bot.scan_channel_history(channel)
        except (discord.Forbidden, discord.HTTPException) as exc:
            await interaction.followup.send(
                f"The scan stopped because Discord denied a history request: {exc}", ephemeral=True
            )
            return
        await interaction.followup.send(
            f"Scanned **{scanned:,}** messages in {channel.mention}; found **{matches:,}** biome matches in webhook embeds.",
            ephemeral=True,
        )

    @app_commands.command(name="list", description="Show all monitored channels")
    @app_commands.guild_only()
    async def list_channels(self, interaction: discord.Interaction) -> None:
        rows = self.bot.db.list_channels(interaction.guild_id)
        if not rows:
            await interaction.response.send_message(
                "No channels are being monitored yet. Use `/channel add`.", ephemeral=True
            )
            return
        lines = [f"• <#{row['channel_id']}>" for row in rows if row["active"]]
        await interaction.response.send_message("**Monitored channels**\n" + "\n".join(lines), ephemeral=True)


class StatsGroup(app_commands.Group):
    def __init__(self, bot: SolsMacroStatsBot) -> None:
        super().__init__(name="stats", description="View and configure the all-time biome statistics")
        self.bot = bot

    @app_commands.command(name="set-channel", description="Choose where the live statistics embed is posted")
    @app_commands.describe(channel="Read-only channel where the bot should post its statistics")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def set_channel(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        member = interaction.guild.me if interaction.guild else None
        perms = channel.permissions_for(member) if member else None
        if (not perms or not perms.view_channel or not perms.read_message_history
                or not perms.send_messages or not perms.embed_links or not perms.manage_messages):
            await interaction.response.send_message(
                "I need **View Channel**, **Read Message History**, **Send Messages**, **Embed Links**, and **Manage Messages** in the statistics channel.",
                ephemeral=True,
            )
            return
        self.bot.db.set_stats_target(interaction.guild_id, channel.id, None)
        await interaction.response.defer(ephemeral=True)
        sent = await self.bot.publish_stats(interaction.guild_id)
        if sent:
            await interaction.followup.send(
                f"Statistics channel set to {channel.mention}. I'll update that embed automatically.",
                ephemeral=True,
            )
        else:
            await interaction.followup.send(
                "I saved the channel, but couldn't post. Check my channel permissions.", ephemeral=True
            )

    @app_commands.command(name="show", description="Show the current all-time biome statistics")
    @app_commands.guild_only()
    async def show(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=self.bot.build_stats_embed(interaction.guild_id), ephemeral=True
        )

    @app_commands.command(name="refresh", description="Immediately refresh the public statistics embed")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def refresh(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        sent = await self.bot.publish_stats(interaction.guild_id)
        if sent:
            message = "Statistics embed refreshed."
        else:
            message = "I couldn't refresh it. Set a statistics channel with `/stats set-channel` first."
        await interaction.followup.send(message, ephemeral=True)


class BiomeGroup(app_commands.Group):
    def __init__(self, bot: SolsMacroStatsBot) -> None:
        super().__init__(name="biome", description="Manage the biome registry and manual count overrides")
        self.bot = bot

    @app_commands.command(name="list", description="List the biomes this server recognizes")
    @app_commands.guild_only()
    async def list_biomes(self, interaction: discord.Interaction) -> None:
        biomes = self.bot.db.get_biomes(interaction.guild_id)
        lines = [f"• **{item['name']}** ({item['category']})" for item in biomes]
        text = "\n".join(lines)
        if len(text) > 1800:
            text = text[:1800] + "\n…"
        await interaction.response.send_message("**Recognized biomes**\n" + (text or "None"), ephemeral=True)

    @app_commands.command(name="register", description="Register a new biome name and optional aliases")
    @app_commands.describe(
        name="Canonical biome name",
        category="Regular, Rare, Limited, Collaboration, Event, or Other",
        aliases="Optional alternate names separated by commas",
    )
    @app_commands.choices(category=[
        app_commands.Choice(name="Regular", value="Regular"),
        app_commands.Choice(name="Rare", value="Rare"),
        app_commands.Choice(name="Limited", value="Limited"),
        app_commands.Choice(name="Collaboration", value="Collaboration"),
        app_commands.Choice(name="Event", value="Event"),
        app_commands.Choice(name="Other", value="Other"),
    ])
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def register(
        self, interaction: discord.Interaction, name: str,
        category: app_commands.Choice[str], aliases: str = "",
    ) -> None:
        alias_list = [item.strip() for item in aliases.split(",") if item.strip()]
        added = self.bot.db.register_biome(interaction.guild_id, name, category.value, alias_list)
        if not added:
            await interaction.response.send_message(f"**{name}** is already registered.", ephemeral=True)
            return
        recovered = self.bot.reprocess_registered_biomes(interaction.guild_id)
        await interaction.response.send_message(
            f"Registered **{name}** under {category.value}. Rechecked stored webhook embeds; {recovered} match(es) are now recognized.",
            ephemeral=True,
        )

    @app_commands.command(name="add-alias", description="Add alternate spellings or names for a registered biome")
    @app_commands.describe(name="Registered biome name", aliases="Alternate names separated by commas")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def add_alias(self, interaction: discord.Interaction, name: str, aliases: str) -> None:
        alias_list = [item.strip() for item in aliases.split(",") if item.strip()]
        if not alias_list:
            await interaction.response.send_message("Enter at least one alias.", ephemeral=True)
            return
        if not self.bot.db.add_biome_aliases(interaction.guild_id, name, alias_list):
            await interaction.response.send_message(
                f"I don't recognize **{name}**. Use `/biome register` first.", ephemeral=True
            )
            return
        recovered = self.bot.reprocess_registered_biomes(interaction.guild_id)
        await interaction.response.send_message(
            f"Added aliases for **{name}**. Rechecked stored webhook embeds; {recovered} match(es) are now recognized.",
            ephemeral=True,
        )

    @app_commands.command(name="override", description="Set the displayed all-time count for a biome")
    @app_commands.describe(name="Registered biome name", count="New displayed all-time count", reason="Why this correction is being made")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def override(
        self, interaction: discord.Interaction, name: str,
        count: app_commands.Range[int, 0, 2_000_000_000], reason: str,
    ) -> None:
        biome = self.bot.db.find_biome(interaction.guild_id, name)
        if not biome:
            await interaction.response.send_message(
                f"I don't recognize **{name}**. Use `/biome list` or `/biome register`.",
                ephemeral=True,
            )
            return
        self.bot.db.set_override(
            interaction.guild_id, biome["biome_key"], int(count), reason, interaction.user.id
        )
        self.bot.schedule_stats_refresh(interaction.guild_id)
        await interaction.response.send_message(
            f"Set **{biome['name']}**'s displayed count to **{count:,}**. Automatic detections remain preserved.",
            ephemeral=True,
        )

    @app_commands.command(name="clear-override", description="Remove a manual count override")
    @app_commands.describe(name="Registered biome name")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def clear_override(self, interaction: discord.Interaction, name: str) -> None:
        biome = self.bot.db.find_biome(interaction.guild_id, name)
        if not biome:
            await interaction.response.send_message(f"I don't recognize **{name}**.", ephemeral=True)
            return
        removed = self.bot.db.clear_override(interaction.guild_id, biome["biome_key"])
        self.bot.schedule_stats_refresh(interaction.guild_id)
        message = (
            f"Cleared the override for **{biome['name']}**. Automatic count is active again."
            if removed else f"**{biome['name']}** did not have a manual override."
        )
        await interaction.response.send_message(message, ephemeral=True)

    @app_commands.command(name="unknown", description="Review recent webhook embeds with no recognized biome match")
    @app_commands.checks.has_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def unknown(self, interaction: discord.Interaction) -> None:
        rows = self.bot.db.get_unknown_messages(interaction.guild_id, limit=3)
        if not rows:
            await interaction.response.send_message(
                "No unmatched webhook embeds are waiting for review.", ephemeral=True
            )
            return
        blocks = []
        for row in rows:
            snippet = row["embed_text"].replace(chr(96), "ˋ")[:300] or "(empty embed text)"
            url = f"https://discord.com/channels/{interaction.guild_id}/{row['channel_id']}/{row['message_id']}"
            blocks.append(
                f"Channel: <#{row['channel_id']}> · [Open message]({url})\n{chr(96)*3}\n{snippet}\n{chr(96)*3}"
            )
        await interaction.response.send_message(
            "**Recent unmatched webhook embeds**\n" + "\n".join(blocks), ephemeral=True
        )


bot = SolsMacroStatsBot()


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    if isinstance(error, app_commands.MissingPermissions):
        message = "You need **Manage Server** permission to use that command."
    elif isinstance(error, app_commands.BotMissingPermissions):
        message = "I'm missing these permissions: " + ", ".join(error.missing_permissions)
    else:
        print(f"Slash command error: {type(error).__name__}: {error}")
        message = "That command failed. Check the bot console for details."
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


def main() -> None:
    if not TOKEN:
        raise SystemExit(
            f"DISCORD_TOKEN is missing. Edit {ENV_PATH} and add your bot token, then restart."
        )
    try:
        bot.run(TOKEN, log_handler=None)
    finally:
        bot.db.close()


if __name__ == "__main__":
    main()
