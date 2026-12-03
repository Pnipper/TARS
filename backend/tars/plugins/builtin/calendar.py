"""PHASE 3 — Calendar (Google / Outlook / CalDAV) with encrypted local cache.

Cache: SQLite + SQLCipher (or Fernet-encrypted rows) under the data dir, with
offline writes queued and synced when the network returns.
Feeds the HUD "Up Next" strip via ctx.card("calendar", up_next=[...]).
Tools: cal_agenda, cal_free_time (read); cal_create, cal_move (low); cal_delete (HIGH).
"""
from ..base import TarsPlugin


class CalendarPlugin(TarsPlugin):
    id = "calendar"
    title = "Calendar"
    tab = "CALENDAR"
    phase = 3
    permissions = {"calendar.read", "calendar.write"}

    async def start(self, ctx):
        await super().start(ctx)
        self.status = "PHASE 3"
        # Placeholder so the HUD "Up Next" strip has something to render.
        ctx.card(self.id, up_next=[])


PLUGIN = CalendarPlugin
