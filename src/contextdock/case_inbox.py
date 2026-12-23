"""Read explicitly trusted team reply exports. Never treat arbitrary inbound mail as votes."""

import hashlib
import re
from datetime import UTC, datetime
from email import policy
from email.errors import MessageError
from email.parser import BytesParser

from .stream import _hash


def _reply(raw, participants, reference):
    try:
        mail = BytesParser(policy=policy.strict).parsebytes(raw)

        def single(key):
            values = mail.get_all(key, [])
            if len(values) != 1 or values[0].defects:
                raise ValueError("Expected one clean email header")
            return values[0]

        if str(single("In-Reply-To")).strip() != reference:
            return None
        sender = single("From").addresses
        if len(sender) != 1 or mail.get("Sender") or mail.get("Reply-To"):
            raise ValueError("Ambiguous participant in team response")
        owner = participants.get(sender[0].addr_spec)
        if owner is None:
            return None
        if mail.get_content_type() != "text/plain" or mail.is_multipart() or mail.get_filename():
            raise ValueError("Review complex replies manually")
        text = mail.get_content().strip()
        # An ambiguous follow-up must not leave an old affirmative vote in force.
        return owner, "confirm" if text == "确认" else "reject"
    except (IndexError, LookupError, UnicodeError, RecursionError, MessageError) as exc:
        raise ValueError("Invalid team response. Review the exported message.") from exc


def read(directory, people, reference, meeting, now):
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Select a trusted reply export directory")
    entries = []
    fingerprints = []
    participants = {v: k for k, v in people.items()}
    if len(participants) != len(people):
        raise ValueError("Participant addresses must be unique")
    for file in sorted(directory.glob("*.eml")):
        if (
            len(fingerprints) >= 512
            or file.is_symlink()
            or not file.is_file()
            or not re.fullmatch(r"[0-9]{14}-[0-9]{1,8}", file.stem)
        ):
            raise ValueError("Expected up to 512 timestamped team reply exports")
        when = datetime.strptime(file.stem[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)
        if when > now:
            continue
        with file.open("rb") as fp:
            raw = fp.read(65537)
        if len(raw) > 65536:
            raise ValueError("Reply exceeds 64 KiB")
        fingerprints.append([file.name, hashlib.sha256(raw).hexdigest()])
        vote = _reply(raw, participants, reference)
        if vote:
            sender, kind = vote
            entries.append(
                {
                    "kind": kind,
                    "at": when.isoformat(),
                    "sender": sender,
                    "meeting_uid": meeting["uid"],
                    "sequence": meeting["sequence"],
                }
            )
    return entries, _hash(fingerprints)
