"""HTTP client SDK mirroring the library API (T-017, ADR-0008).

from archive.client import ArchiveClient

async with ArchiveClient("http://127.0.0.1:8795", token) as client:
    brain = client.for_person("person_123")
    result = await brain.recall(RecallQuery(text="..."))
"""

from archive.client.client import ArchiveClient, JobNotFound, RemoteTenant, Unauthorized

__all__ = ["ArchiveClient", "JobNotFound", "RemoteTenant", "Unauthorized"]
