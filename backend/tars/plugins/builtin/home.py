"""PHASE 3 — Home automation (local-first).

Primary bridge: Home Assistant over its LOCAL WebSocket API (ws://homeassistant.local:8123),
so control works with the internet down. MQTT (paho/aiomqtt) as a secondary bridge.
Matter/Zigbee/Z-Wave are reached through HA rather than re-implemented.

Tools: home_list_entities (read), home_set (low: lights/plugs/climate/media/scenes),
home_secure_action (HIGH + require_pin=True: unlock, garage open, alarm disarm).
"""
from ..base import TarsPlugin


class HomePlugin(TarsPlugin):
    id = "home"
    title = "Home"
    tab = "HOME"
    phase = 3
    permissions = {"home.read", "home.control", "home.security"}

    async def start(self, ctx):
        await super().start(ctx)
        self.status = "PHASE 3"


PLUGIN = HomePlugin
