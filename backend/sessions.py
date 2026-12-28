"""Загруженные файлы в памяти: у каждого браузера свой, чужой не виден."""
import secrets
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic

from backend.config import MAX_SESSIONS, MAX_STORED_ITEMS, SESSION_MINUTES


@dataclass
class Session:
    table: object = None
    graph: object = None  # строится один раз при загрузке, правила его не перестраивают
    results: object = None  # ответы правил, считаются один раз при загрузке
    cards: object = None  # счёт -> карточка с оценкой, самые высокие оценки первыми
    skipped_rows: object = None  # из последнего файла, даже если его не приняли: так видно, что исправить
    used_at: float = field(default_factory=lambda: monotonic())

    def size(self):
        return sum(len(part) for part in (self.table, self.cards, self.skipped_rows) if part is not None)


# shortcut: память одного процесса, при нескольких процессах uvicorn нужно общее хранилище
stored = {}  # id -> Session, давно не использованные первыми
lock = Lock()


def touch(session_id, session):
    """Ставит сессию в конец очереди на удаление."""
    stored.pop(session_id, None)
    session.used_at = monotonic()
    stored[session_id] = session


def drop_expired():
    for session_id, session in list(stored.items()):
        if monotonic() - session.used_at <= SESSION_MINUTES * 60:
            break
        del stored[session_id]


def put(session_id, session):
    """Сохраняет и освобождает место. Незнакомый id заменяет новым: его мог придумать кто угодно."""
    if session_id not in stored:
        session_id = secrets.token_urlsafe(32)
    touch(session_id, session)
    while len(stored) > 1 and (len(stored) > MAX_SESSIONS or sum(s.size() for s in stored.values()) > MAX_STORED_ITEMS):
        del stored[next(iter(stored))]
    return session_id


def find(session_id):
    """Сессия или None, если её нет или срок вышел."""
    with lock:
        drop_expired()
        session = stored.get(session_id)
        if session:
            touch(session_id, session)
        return session


def save(session_id, session):
    """Запоминает новый файл вместо прошлого и возвращает id сессии."""
    with lock:
        drop_expired()
        return put(session_id, session)


def save_skipped(session_id, skipped_rows):
    """Файл не приняли: прошлые оценки остаются, меняются только пропущенные строки. Возвращает id или None."""
    with lock:
        drop_expired()
        session = stored.get(session_id)
        if session is None:
            if skipped_rows is None:
                return None
            session = Session()
        session.skipped_rows = skipped_rows
        return put(session_id, session)
