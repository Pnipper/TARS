"""PHASE 4 — Sub-agents ("Little Bots").

Design:
  BotSpec   {id, name, goal, brain: "cloud"|"local", allowed_permissions: set[str],
             trigger: "once" | cron string | event type, max_steps, max_tokens, max_runtime_s}
  BotRunner an asyncio.Task running a tool-calling loop against its assigned brain,
            receiving ONLY registry.all_tools(allowed=spec.allowed_permissions).
            Every tool goes through registry.call_tool(..., allowed=..., caller=bot.name),
            so high-impact tools always hit the confirmation overlay.
  Supervisor enforces step/token/runtime limits, PAUSE/STOP/DELETE, persistence of
            bot specs to data_dir/bots.json, and streams status/logs:
            hub.emit("bot.update", id, status RUNNING|IDLE|WAITING APPROVAL|DONE|ERROR, log=...)
  Privacy:  a bot assigned to "local" can never be handed cloud-only tools or cloud context.
"""
from ..base import TarsPlugin


class BotsPlugin(TarsPlugin):
    id = "bots"
    title = "Little Bots"
    tab = "BOTS"
    phase = 4
    permissions = {"bots.spawn"}

    async def start(self, ctx):
        await super().start(ctx)
        self.status = "PHASE 4"
        ctx.card(self.id, bots=[])


PLUGIN = BotsPlugin
