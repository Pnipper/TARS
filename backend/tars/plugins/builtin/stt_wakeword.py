"""PHASE 2 — Local STT + wake word + push-to-talk + barge-in.

Planned implementation:
  * Mic capture: sounddevice InputStream, 16 kHz mono, 30 ms frames.
  * VAD: silero-vad (ONNX) gating speech segments.
  * Wake word: openWakeWord with a custom "hey tars" model (CPU < 2%).
  * STT: faster-whisper (small.en / distil-large-v3, int8) on VAD segments.
  * Barge-in: when VAD fires while pipeline == SPEAKING -> speech.stop().
    Use the player's output as an echo reference (or a headset) so TARS
    doesn't interrupt itself.
  * Follow-up window: after SPEAKING -> STANDBY, listen N seconds without wake word.
  * Emits: transcript.partial / transcript.final / audio.level(source="mic").
  * Respects settings.mic_muted as a hard kill-switch (stream stopped, not just ignored).

The Conversation already accepts text from any source, so this plugin only
needs to call ``conversation.handle_text(text, source="voice")``.
"""
from ..base import TarsPlugin


class SttWakeWordPlugin(TarsPlugin):
    id = "stt_wakeword"
    title = "Voice Input"
    tab = None
    phase = 2
    permissions = {"audio.mic"}

    async def start(self, ctx):
        await super().start(ctx)
        self.status = "PHASE 2"


PLUGIN = SttWakeWordPlugin
