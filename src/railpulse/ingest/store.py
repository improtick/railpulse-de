"""Where raw files go. One small interface, two implementations (Azure and in-memory)."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Protocol

from azure.core.credentials import AzureSasCredential, TokenCredential
from azure.core.exceptions import ResourceNotFoundError
from azure.storage.blob import BlobServiceClient


class RawStore(Protocol):
    """The raw zone: write-once paths, overwrite only to make re-runs idempotent."""

    def exists(self, path: str) -> bool:
        """True if a file is already landed at ``path``."""
        ...

    def write(self, path: str, data: bytes) -> None:
        """Land ``data`` at ``path``, replacing a file from an earlier run of the same slot."""
        ...

    def write_stream(self, path: str, chunks: Iterable[bytes]) -> None:
        """Land a large download chunk by chunk without holding it in memory."""
        ...

    def list_paths(self, prefix: str) -> list[str]:
        """Every file path that starts with ``prefix``."""
        ...

    def read(self, path: str) -> bytes:
        """The bytes landed at ``path``."""
        ...


class BlobRawStore:
    """ADLS Gen2 container, reached with an Entra identity or a user delegation SAS (no keys)."""

    def __init__(
        self, account: str, container: str, credential: TokenCredential | AzureSasCredential
    ) -> None:
        """Connect to ``https://{account}.blob.core.windows.net/{container}``."""
        service = BlobServiceClient(f"https://{account}.blob.core.windows.net", credential)
        self._container = service.get_container_client(container)

    def exists(self, path: str) -> bool:
        """True if the blob exists."""
        try:
            self._container.get_blob_client(path).get_blob_properties()
        except ResourceNotFoundError:
            return False
        return True

    def write(self, path: str, data: bytes) -> None:
        """Upload, overwriting the same path from an earlier run."""
        self._container.upload_blob(path, data, overwrite=True)

    def write_stream(self, path: str, chunks: Iterable[bytes]) -> None:
        """Block upload: blocks are committed together at the end, so no half files."""
        self._container.upload_blob(path, chunks, overwrite=True)

    def list_paths(self, prefix: str) -> list[str]:
        """Flat listing; on ADLS Gen2 folder entries come back too, so callers match file names."""
        return list(self._container.list_blob_names(name_starts_with=prefix))

    def read(self, path: str) -> bytes:
        """Download the whole blob."""
        return self._container.download_blob(path).readall()


class MemoryStore:
    """In-memory raw zone for tests."""

    def __init__(self) -> None:
        """Start empty."""
        self.files: dict[str, bytes] = {}

    def exists(self, path: str) -> bool:
        """True if written."""
        return path in self.files

    def write(self, path: str, data: bytes) -> None:
        """Keep the bytes."""
        self.files[path] = data

    def write_stream(self, path: str, chunks: Iterable[bytes]) -> None:
        """Join the chunks."""
        self.files[path] = b"".join(chunks)

    def list_paths(self, prefix: str) -> list[str]:
        """Paths written under ``prefix``."""
        return sorted(p for p in self.files if p.startswith(prefix))

    def read(self, path: str) -> bytes:
        """The bytes written at ``path``."""
        return self.files[path]
