from __future__ import annotations

import re
import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from app.config import get_settings


def sanitize_filename(filename: str) -> str:
    name = Path(filename).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip()
    return name or "document"


class StorageService(ABC):
    """Abstract storage interface so local disk can later swap to S3 / Cloudflare R2."""

    @abstractmethod
    def save(self, user_id: str, doc_id: str, filename: str, data: bytes) -> str:
        raise NotImplementedError

    @abstractmethod
    def read_bytes(self, storage_path: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_local_path(self, storage_path: str) -> Path:
        raise NotImplementedError


class LocalFileStorage(StorageService):
    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = (base_dir or get_settings().resolved_storage_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save(self, user_id: str, doc_id: str, filename: str, data: bytes) -> str:
        safe_user = sanitize_filename(user_id)
        safe_doc = sanitize_filename(doc_id)
        safe_name = sanitize_filename(filename)
        target_dir = self.base_dir / safe_user / safe_doc
        target_dir.mkdir(parents=True, exist_ok=True)
        target_file = target_dir / safe_name
        target_file.write_bytes(data)
        return f"{safe_user}/{safe_doc}/{safe_name}"

    def get_local_path(self, storage_path: str) -> Path:
        resolved = (self.base_dir / storage_path).resolve()
        if not resolved.is_relative_to(self.base_dir):
            raise ValueError("Invalid storage path traversal attempt")
        return resolved

    def read_bytes(self, storage_path: str) -> bytes:
        return self.get_local_path(storage_path).read_bytes()

    def delete(self, storage_path: str) -> None:
        if not storage_path:
            return
        file_path = self.get_local_path(storage_path)
        doc_dir = file_path.parent
        if file_path.exists():
            file_path.unlink(missing_ok=True)
        if doc_dir.exists() and doc_dir != self.base_dir and doc_dir.parent != self.base_dir:
            shutil.rmtree(doc_dir, ignore_errors=True)


def get_storage_service() -> StorageService:
    return LocalFileStorage()
