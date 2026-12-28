"""Short-lived, per-tab workspaces. No persistence or credentials here."""
import math
from array import array
from dataclasses import dataclass, field
from threading import RLock
from time import monotonic
from uuid import UUID, uuid4

from .config import DocumentError, ServiceError

IDLE_SECONDS = 3600
MAX_WORKSPACES = 64
MAX_FILES = 10
MAX_MESSAGES = 100


@dataclass(frozen=True)
class Identity:
    key: str
    account: str | None


class AccessDenied(Exception):
    """The request does not carry the account that owns this workspace."""


@dataclass
class Document:
    digest: str
    name: str
    units: int
    ocr_pages: int
    tables: list
    sections: list
    chunks: list
    vectors: list | None = None
    id: UUID = field(default_factory=uuid4)

    def info(self):
        return dict(id=self.id, name=self.name, units=self.units,
                    ocr_pages=self.ocr_pages, table_count=len(self.tables))

    def passages(self, query=None, limit=5):
        indices = range(len(self.chunks))
        if query is not None:
            def similarity(i):
                vector = self.vectors[i]
                return math.sumprod(vector, query) / (math.sqrt(math.sumprod(vector, vector)) or 1)
            indices = sorted(indices, key=similarity, reverse=True)[:limit]
        return [dict(name=self.name, position=i, location=self.chunks[i][0],
                     content=self.chunks[i][1], missing=self.vectors is None) for i in indices]


@dataclass
class Exchange:
    ids: tuple
    question: str
    result: dict
    id: UUID = field(default_factory=uuid4)


@dataclass
class Workspace:
    documents: dict = field(default_factory=dict)
    messages: list = field(default_factory=list)
    touched: float = field(default_factory=monotonic)
    lock: RLock = field(default_factory=RLock)
    account: str | None = None

    def add(self, doc):
        with self.lock:
            for existing in self.documents.values():
                if existing.digest == doc.digest:
                    return existing
            if len(self.documents) >= MAX_FILES:
                raise DocumentError("Remove a document before adding more files.")
            self.documents[doc.id] = doc
            return doc

    def selected(self, ids):
        with self.lock:
            if len(set(ids)) != len(ids) or not set(ids) <= self.documents.keys():
                raise KeyError("Document unavailable")
            return [self.documents[i] for i in ids]

    def remove(self, doc_id):
        with self.lock:
            if self.documents.pop(doc_id, None) is None:
                return False
            self.messages = [m for m in self.messages if doc_id not in m.ids]
            return True

    def remember(self, item):
        with self.lock:
            if set(item.ids) <= self.documents.keys() and all(m.id != item.id for m in self.messages):
                self.messages.append(item)
                del self.messages[:-MAX_MESSAGES]

    def history(self, ids):
        key = tuple(sorted(ids))
        with self.lock:
            return [dict(question=m.question, **m.result) for m in self.messages if m.ids == key]


_active = {}
_lock = RLock()


def expire():
    now = monotonic()
    with _lock:
        for key in list(_active):
            if now - _active[key].touched >= IDLE_SECONDS:
                del _active[key]


def _identity(owner):
    return owner if isinstance(owner, Identity) else Identity(owner, None)


def _check(identity, session):
    if session and session.account and session.account != identity.account:
        raise AccessDenied()


def clear(owner):
    identity = _identity(owner)
    with _lock:
        _check(identity, _active.get(identity.key))
        _active.pop(identity.key, None)


def current(owner, create=True):
    identity = _identity(owner)
    with _lock:
        expire()
        workspace = _active.get(identity.key)
        _check(identity, workspace)
        if workspace is None:
            if not create:
                return None
            if len(_active) >= MAX_WORKSPACES:
                raise ServiceError("All temporary workspaces are busy. Try again later.")
            workspace = _active[identity.key] = Workspace(account=identity.account)
        elif identity.account and not workspace.account:
            # Old guest requests must never see new documents restored after sign-in.
            with workspace.lock:
                workspace = _active[identity.key] = Workspace(
                    documents=workspace.documents.copy(), messages=workspace.messages.copy(),
                    account=identity.account)
        workspace.touched = monotonic()
        return workspace


def insert(owner, name, digest, parsed, chunks):
    doc = Document(digest, name, parsed.units, parsed.ocr_pages,
                   parsed.tables, parsed.sections, chunks)
    return current(owner).add(doc).info()


def passages(owner, doc_id, query=None, limit=5):
    doc, = current(owner).selected([doc_id])
    return doc.passages(query, limit)


def set_vectors(owner, doc_id, vectors):
    doc, = current(owner).selected([doc_id])
    if len(vectors) != len(doc.chunks):
        raise ServiceError("The embedding count does not match this document.")
    doc.vectors = [array("f", v) for v in vectors]
