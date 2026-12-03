"""PHASE 3 — Email (Gmail API / Microsoft Graph / IMAP+SMTP).

Tools to implement (permission → impact):
  email_list_unread      email.read   read
  email_summarize_thread email.read   read
  email_search           email.read   read
  email_draft_reply      email.draft  low
  email_send             email.send   HIGH  (confirmation overlay, always)
  email_archive / label  email.modify low
  email_delete           email.modify HIGH
Tokens stored in the OS keychain (keyring), never in settings.json.
Private-mode rule: in LOCAL mode, email content is only summarized by the local brain.
"""
from ..base import TarsPlugin


class EmailPlugin(TarsPlugin):
    id = "email"
    title = "Mail"
    tab = "MAIL"
    phase = 3
    permissions = {"email.read", "email.draft", "email.send", "email.modify"}

    async def start(self, ctx):
        await super().start(ctx)
        self.status = "PHASE 3"


PLUGIN = EmailPlugin
