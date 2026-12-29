"""Загруженные файлы в памяти: у каждого браузера свой, чужой не виден."""
import secrets
from collections import Counter
from dataclasses import dataclass, field, replace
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
    address: str = ""  # IP посетителя: место освобождаем за счёт того, кто занял больше всех
    used_at: float = field(default_factory=lambda: monotonic())
    explanations: dict = field(default_factory=dict)  # (счёт, язык) -> (ответ, до какого времени годен); новый файл начинает с пустого
    asking: dict = field(default_factory=dict)  # (счёт, язык) -> замок, пока LLM думает
    labels: object = None  # счёт -> схема из разметки, только для экрана «Качество»; новый файл начинает без неё
    crypto: object = None  # связи с кошельками; сами криптопереводы не храним, новый файл начинает без связей

    def size(self):
        parts = sum(len(part) for part in (self.table, self.cards, self.skipped_rows, self.labels) if part is not None)
        return parts + sum(link["match_count"] for link in self.crypto or ())


RUN = secrets.token_hex(4)  # метка запуска в начале id: по ней видно, что данные пропали из-за перезапуска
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
    """Сохраняет и освобождает место. Незнакомый id заменяет новым: его мог придумать кто угодно.

    Удаляет давний файл того адреса, который занял больше всех: один посетитель не вытеснит остальных.
    Если больше всех занимает сам новый файл, не сохраняет его, ничего не удаляет и возвращает None.
    """
    if session_id not in stored:
        session_id = f"{RUN}.{secrets.token_urlsafe(32)}"
    session.used_at = monotonic()
    kept = {other: old for other, old in stored.items() if other != session_id} | {session_id: session}
    while len(kept) > 1:
        too_many_files = len(kept) > MAX_SESSIONS
        if not too_many_files and sum(s.size() for s in kept.values()) <= MAX_STORED_ITEMS:
            break
        taken = Counter()
        for old in kept.values():
            taken[old.address] += 1 if too_many_files else old.size()
        greedy = max(taken, key=taken.get)  # из равных тот, чей файл не нужен дольше всех
        oldest = next(other for other, old in kept.items() if old.address == greedy)
        if oldest == session_id:
            return None
        del kept[oldest]
    stored.clear()
    stored.update(kept)
    return session_id


def from_last_run(session_id):
    """Выдан ли id прошлым запуском сервера: тогда файл пропал не из-за срока."""
    return "." in (session_id or "") and not session_id.startswith(RUN)


def find(session_id):
    """Сессия или None, если её нет или срок вышел."""
    with lock:
        drop_expired()
        session = stored.get(session_id)
        if session:
            touch(session_id, session)
        return session


def save(session_id, session):
    """Запоминает новый файл вместо прошлого и возвращает id сессии или None, если места нет."""
    with lock:
        drop_expired()
        return put(session_id, session)


def save_skipped(session_id, skipped_rows, address=""):
    """Файл не приняли: прошлые оценки остаются, меняются только пропущенные строки. Возвращает id или None."""
    with lock:
        drop_expired()
        session = stored.get(session_id)
        if session is None:
            if skipped_rows is None:
                return None
            session = Session(address=address)
        return put(session_id, replace(session, skipped_rows=skipped_rows))
