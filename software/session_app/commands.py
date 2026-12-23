"""The logger's command journal (``commands_sent.jsonl``) read as it grows.

Pure reading: the app wrote the inbox lines (their number is the ``line`` of the
journal), the logger journals each step: queued, sent, acked (with ``result`` and,
for SET_PPG_LED, ``generation``), unknown, expired, rejected, not_sent,
session_changed, late_ack, and ``closed`` when it takes no more commands. A half-written
last line waits for the next read.
"""

import json
from pathlib import Path

TERMINAL = ("acked", "unknown", "expired", "rejected", "not_sent", "session_changed")


class CommandJournal:
    def __init__(self, recording_dir):
        self.path = Path(recording_dir) / "commands_sent.jsonl"
        self.offset = 0

    def read(self):
        """New complete entries since the last call (``[]`` before the file exists)."""
        if not self.path.is_file():
            return []
        with open(self.path, "rb") as handle:
            handle.seek(self.offset)
            data = handle.read()
        cut = data.rfind(b"\n") + 1
        self.offset += cut
        out = []
        for line in data[:cut].decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                out.append({"event": "unreadable_journal_line", "text": line[:200]})
        return out


class InboxWriter:
    """Inbox lines written by the app, numbered as the logger numbers them (the
    app is the only writer of its recording's inbox)."""

    def __init__(self, recording_dir):
        self.recording_dir = Path(recording_dir)
        self.lines = 0

    def send(self, entry):
        """Append ``entry``; returns its line number."""
        from scripts.device_command import queue_command

        queue_command(self.recording_dir, entry)
        self.lines += 1
        return self.lines
