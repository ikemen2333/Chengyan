"""Local SQLite session persistence with optional incognito (memory-only) support."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import time
import uuid
from . import settings as _settings


class SessionStore:
    def __init__(self, db_path=None):
        self.path = Path(db_path or _settings.DATA / 'sessions.sqlite3')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    mode TEXT DEFAULT 'chat',
                    course TEXT DEFAULT '全部课程',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    image BLOB,
                    result_json TEXT,
                    created_at REAL NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS turns_session ON turns(session_id, seq);
            ''')

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    def create_session(self, title='新对话', mode='chat', course='全部课程'):
        sid = uuid.uuid4().hex[:12]
        now = time.time()
        with self.connect() as db:
            db.execute(
                'INSERT INTO sessions(id,title,mode,course,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                (sid, title, mode, course, now, now),
            )
        return {
            'id': sid,
            'title': title,
            'mode': mode,
            'course': course,
            'created_at': now,
            'updated_at': now,
            'records': [],
            'history': [],
        }

    def list_sessions(self, query='', limit=60):
        q = (query or '').strip()
        with self.connect() as db:
            if q:
                like = f'%{q}%'
                rows = db.execute(
                    '''SELECT DISTINCT s.* FROM sessions s
                       LEFT JOIN turns t ON s.id = t.session_id
                       WHERE s.title LIKE ? OR t.question LIKE ? OR t.result_json LIKE ?
                       ORDER BY s.updated_at DESC LIMIT ?''',
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    'SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?',
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def load_session(self, sid):
        with self.connect() as db:
            row = db.execute('SELECT * FROM sessions WHERE id=?', (sid,)).fetchone()
            if not row:
                return None
            turn_rows = db.execute(
                'SELECT * FROM turns WHERE session_id=? ORDER BY seq ASC',
                (sid,),
            ).fetchall()
        records = []
        history = []
        for tr in turn_rows:
            result = json.loads(tr['result_json']) if tr['result_json'] else None
            record = {
                'id': tr['id'],
                'question': tr['question'],
                'image': bytes(tr['image']) if tr['image'] else None,
                'result': result,
            }
            records.append(record)
            if result and result.get('history'):
                history.extend(result['history'])
            elif result and result.get('answer'):
                history.append({'role': 'user', 'content': tr['question']})
                history.append({'role': 'assistant', 'content': result['answer']})
        session = dict(row)
        session['records'] = records
        session['history'] = history
        return session

    def save_session_turns(self, session):
        sid = session.get('id')
        if not sid:
            return
        now = time.time()
        with self.connect() as db:
            exists = db.execute('SELECT 1 FROM sessions WHERE id=?', (sid,)).fetchone()
            if not exists:
                db.execute(
                    'INSERT INTO sessions(id,title,mode,course,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                    (sid, session.get('title', '新对话'), session.get('mode', 'chat'), session.get('course', '全部课程'), now, now),
                )
            else:
                db.execute(
                    'UPDATE sessions SET title=?, mode=?, course=?, updated_at=? WHERE id=?',
                    (session.get('title', '新对话'), session.get('mode', 'chat'), session.get('course', '全部课程'), now, sid),
                )
            db.execute('DELETE FROM turns WHERE session_id=?', (sid,))
            for seq, rec in enumerate(session.get('records', [])):
                res = rec.get('result')
                db.execute(
                    'INSERT INTO turns(session_id,seq,question,image,result_json,created_at) VALUES (?,?,?,?,?,?)',
                    (
                        sid,
                        seq,
                        rec.get('question', ''),
                        rec.get('image'),
                        json.dumps(res, ensure_ascii=False) if res is not None else None,
                        now,
                    ),
                )

    def rename_session(self, sid, title):
        title = title.strip() or '新对话'
        with self.connect() as db:
            db.execute('UPDATE sessions SET title=?, updated_at=? WHERE id=?', (title, time.time(), sid))

    def delete_session(self, sid):
        with self.connect() as db:
            db.execute('DELETE FROM sessions WHERE id=?', (sid,))
