"""Local knowledge base: pre-indexed extraction, auto-summaries/keywords, fast matrix hybrid search, and context lookup."""
from collections import Counter
from contextlib import contextmanager
import hashlib
import math
import re
import shutil
import sqlite3
import time
from pathlib import Path
import numpy as np
from .paths import DATA
from .ocr import ocr_image
from .transport import Cancelled, checked


STOPWORDS = {
    'the', 'and', 'for', 'that', 'this', 'with', 'what', 'which', 'is', 'are', 'from', 'have',
    'will', 'your', 'about', 'into', 'they', 'their', 'been', 'were', 'when', 'where', 'also',
    'its', 'can', 'may', 'use', 'used', 'using', 'how', 'why', 'who', 'all', 'one', 'two', 'new',
    'more', 'most', 'some', 'only', 'than', 'then', 'over', 'such', 'note', 'example', 'examples',
    'pdf', 'page', 'slide', 'copyright', 'inc', 'rights', 'reserved', 'figure', 'table',
    'should', 'would', 'could', 'must', 'does', 'not', 'but', 'our', 'out', 'has', 'had', 'was',
    'each', 'other', 'between', 'make',
    '的', '了', '在', '是', '和', '与', '及', '或', '有', '为', '对', '把', '被', '将', '由',
    '请问', '什么', '如何', '这个', '那个', '问题', '答案', '一下', '截图', '解答', '中的',
    '先给', '再给', '简要', '依据', '可以', '需要', '进行', '使用', '通过', '一个', '一种',
    '我们', '你们', '他们', '这里', '那里', '没有', '不是', '因为', '所以', '如果', '但是', '例如',
}


def terms(text):
    text = text.lower()
    result = re.findall(r'[a-z][a-z0-9_]{1,}|\d+(?:\.\d+)?', text)
    for run in re.findall(r'[\u3400-\u9fff]+', text):
        result.extend(run[i:i + 2] for i in range(len(run) - 1))
        if len(run) == 1:
            result.append(run)
    return [t for t in result if t not in STOPWORDS]


_BOILERPLATE_RE = re.compile(r'©\s*20\d\d[^\n]*|^\s*\d{1,3}\.?\s*$', re.MULTILINE)


def _strip_running_headers(chunks_list):
    """Universal cross-page filter: drop short edge lines repeating in >=50% of pages."""
    by_loc = {}
    for loc, part in chunks_list:
        by_loc.setdefault(str(loc), []).append(part)
    if len(by_loc) < 4:
        return '\n'.join(part for _, part in chunks_list)
    edge_counts = Counter()
    for parts in by_loc.values():
        lines = [ln.strip() for p in parts for ln in p.splitlines() if ln.strip()]
        if len(lines) < 3:
            continue
        edges = (lines[:2] + lines[-2:]) if len(lines) >= 5 else [lines[0], lines[-1]]
        seen_here = set()
        for ln in edges:
            norm = re.sub(r'\d+', '#', ln)
            if 2 <= len(norm) <= 60 and norm not in seen_here:
                seen_here.add(norm)
                edge_counts[norm] += 1
    threshold = max(3, (len(by_loc) + 1) // 2)
    boilerplate = {k for k, cnt in edge_counts.items() if cnt >= threshold}
    if not boilerplate:
        return '\n'.join(part for _, part in chunks_list)
    kept = []
    for _, part in chunks_list:
        for ln in part.splitlines():
            s = ln.strip()
            if s and len(s) <= 72 and re.sub(r'\d+', '#', s) in boilerplate:
                continue
            kept.append(ln)
    return '\n'.join(kept)


def extract_metadata(chunks_list, fallback_name=''):
    """Pre-compute balanced bilingual topic keywords and clean summary at import time."""
    raw_text = '\n'.join(part for _, part in chunks_list)
    filtered_text = _strip_running_headers(chunks_list)
    full_text = _BOILERPLATE_RE.sub(' ', filtered_text)
    en_words = re.findall(r'[A-Za-z][A-Za-z0-9_+-]{2,}', full_text)
    zh_splitter = re.compile(r'(?:[的了在是和与及或有把被将由按等中上下里着过得地]|包括|通过|使用|进行|可以|需要|以及|关于|属于|对应|称为|用于)+')

    en_counts = Counter()
    en_forms = {}
    for w in en_words:
        wl = w.lower()
        if wl in STOPWORDS or wl.isdigit():
            continue
        en_counts[wl] += 1
        prev = en_forms.get(wl)
        if prev is None:
            en_forms[wl] = w
        elif w.isupper() and not prev.isupper():
            en_forms[wl] = w
        elif prev.istitle() and w.islower():
            en_forms[wl] = w

    zh_counts = Counter()
    for block in re.findall(r'[\u4e00-\u9fff]+', full_text):
        for seg in zh_splitter.split(block):
            seg = seg.strip()
            if 2 <= len(seg) <= 6 and seg not in STOPWORDS:
                zh_counts[seg] += 1
            elif len(seg) > 6:
                for piece in (seg[:4], seg[-4:]):
                    if piece not in STOPWORDS:
                        zh_counts[piece] += 1

    zh_candidates = [k for k, _ in zh_counts.most_common(16)]
    en_candidates = [en_forms[k] for k, _ in en_counts.most_common(16)]

    def _dedup_pick(cands, existing, limit):
        picked = []
        for item in cands:
            low = item.lower()
            if any(low == ex.lower() or (len(low) >= 2 and low in ex.lower()) for ex in existing + picked):
                continue
            picked.append(item)
            if len(picked) >= limit:
                break
        return picked

    zh_pick = _dedup_pick(zh_candidates, [], 4)
    en_pick = _dedup_pick(en_candidates, zh_pick, 4)
    top_kw = zh_pick + en_pick
    if len(top_kw) < 8:
        top_kw.extend(_dedup_pick(zh_candidates + en_candidates, top_kw, 8 - len(top_kw)))

    lines = [re.sub(r'\s+', ' ', ln).strip() for ln in full_text.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 6]
    summary_parts = []
    char_total = 0
    for ln in lines[:12]:
        if char_total + len(ln) > 220:
            rem = 220 - char_total
            if rem > 20:
                summary_parts.append(ln[:rem].rstrip() + '…')
            break
        summary_parts.append(ln)
        char_total += len(ln)
    summary = ' / '.join(summary_parts) if summary_parts else (fallback_name or '已索引文档')
    keywords_str = '、'.join(top_kw[:8])
    return summary, keywords_str, len(raw_text)


def split_text(text, limit=1400, overlap=180):
    text = re.sub(r'[ \t]+', ' ', text).strip()
    while text:
        if len(text) <= limit:
            yield text
            return
        end = max(text.rfind('\n', limit // 2, limit), text.rfind('。', limit // 2, limit))
        end = end + 1 if end >= limit // 2 else limit
        yield text[:end].strip()
        text = text[max(end - overlap, 1):].strip()


SUPPORTED = {'.pdf', '.pptx', '.docx', '.txt', '.md', '.png', '.jpg', '.jpeg'}


def extract_pages(path, progress=lambda _: None, cancel=None):
    suffix = path.suffix.lower()
    if suffix == '.pdf':
        import pymupdf
        with pymupdf.open(path) as doc:
            for index, page in enumerate(doc):
                checked(cancel)
                progress(f'读取 PDF 第 {index + 1}/{len(doc)} 页')
                text = page.get_text(sort=True).strip()
                if len(re.sub(r'\s', '', text)) < 25:
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.8, 1.8))
                    text = ocr_image(pix.tobytes('png'))
                yield index + 1, text
    elif suffix == '.pptx':
        from pptx import Presentation
        prs = Presentation(path)
        raster_types = {'image/png', 'image/jpeg', 'image/bmp', 'image/webp'}
        for index, slide in enumerate(prs.slides):
            checked(cancel)
            progress(f'读取幻灯片 {index + 1}/{len(prs.slides)}')
            pieces = []
            image_blobs = []

            def read_shapes(shapes):
                for shape in shapes:
                    if shape.shape_type == 6:
                        read_shapes(shape.shapes)
                    elif getattr(shape, 'has_table', False):
                        pieces.extend(' | '.join(c.text for c in row.cells) for row in shape.table.rows)
                    elif getattr(shape, 'has_text_frame', False):
                        pieces.append(shape.text)
                    elif shape.shape_type == 13:
                        try:
                            img = shape.image
                            if getattr(img, 'content_type', '').lower() in raster_types and len(img.blob) >= 15000:
                                image_blobs.append(img.blob)
                        except Exception:
                            pass

            read_shapes(slide.shapes)
            if slide.has_notes_slide:
                ntf = getattr(slide.notes_slide, 'notes_text_frame', None)
                if ntf is not None and ntf.text:
                    pieces.append(ntf.text)
            text = '\n'.join(pieces)
            if len(re.sub(r'\s', '', text)) < 160 and image_blobs:
                for blob in image_blobs[:4]:
                    try:
                        ocr_txt = ocr_image(blob)
                        if ocr_txt:
                            pieces.append(ocr_txt)
                    except Exception:
                        pass
                text = '\n'.join(pieces)
            yield index + 1, text
    elif suffix == '.docx':
        from docx import Document
        doc = Document(path)
        for index, p in enumerate(doc.paragraphs):
            checked(cancel)
            if p.text.strip():
                yield f'段落 {index + 1}', p.text
        for index, table in enumerate(doc.tables):
            checked(cancel)
            yield f'表格 {index + 1}', '\n'.join(' | '.join(c.text for c in row.cells) for row in table.rows)
    elif suffix in {'.png', '.jpg', '.jpeg'}:
        yield 1, ocr_image(path.read_bytes())
    elif suffix in {'.txt', '.md'}:
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = raw.decode('gb18030', errors='replace')
        yield '全文', text
    else:
        raise ValueError('不支持的格式：' + suffix)


def _embed_texts(ollama, texts, gpu=True):
    try:
        return ollama.embed(texts, gpu=gpu)
    except TypeError:
        return ollama.embed(texts)


class Library:
    def __init__(self, db_path=None):
        self.path = Path(db_path or DATA / 'library.sqlite3')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, name TEXT, path TEXT, course TEXT, imported REAL,
                    summary TEXT DEFAULT '', keywords TEXT DEFAULT '', char_count INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY, document_id TEXT, location TEXT, text TEXT,
                    vector BLOB, embedding_model TEXT,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE);
                CREATE INDEX IF NOT EXISTS chunk_doc ON chunks(document_id);
            ''')
            cols = {r['name'] for r in db.execute('PRAGMA table_info(documents)').fetchall()}
            if 'summary' not in cols:
                db.execute("ALTER TABLE documents ADD COLUMN summary TEXT DEFAULT ''")
            if 'keywords' not in cols:
                db.execute("ALTER TABLE documents ADD COLUMN keywords TEXT DEFAULT ''")
            if 'char_count' not in cols:
                db.execute('ALTER TABLE documents ADD COLUMN char_count INTEGER DEFAULT 0')

            for row in db.execute('SELECT id,name,path,summary FROM documents').fetchall():
                if row['path'] and not Path(row['path']).exists():
                    relocated = DATA / 'documents' / row['id'][:16] / row['name']
                    if relocated.exists():
                        db.execute('UPDATE documents SET path=? WHERE id=?', (str(relocated), row['id']))
                if not (row['summary'] or '').strip():
                    crows = db.execute('SELECT location, text FROM chunks WHERE document_id=? ORDER BY id ASC', (row['id'],)).fetchall()
                    if crows:
                        summary, kw, chars = extract_metadata([(r['location'], r['text']) for r in crows], row['name'])
                        db.execute('UPDATE documents SET summary=?, keywords=?, char_count=? WHERE id=?', (summary, kw, chars, row['id']))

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

    def documents(self, course='全部课程'):
        with self.connect() as db:
            sql = (
                'SELECT d.*, COUNT(c.id) AS chunks, COUNT(c.vector) AS embedded_chunks '
                'FROM documents d LEFT JOIN chunks c ON d.id=c.document_id '
            )
            if course and course not in ('全部课程', '全部资料'):
                rows = db.execute(sql + 'WHERE d.course=? GROUP BY d.id ORDER BY imported DESC', (course,)).fetchall()
            else:
                rows = db.execute(sql + 'GROUP BY d.id ORDER BY imported DESC').fetchall()
            return [dict(r) for r in rows]

    def document_chunks(self, doc_id, limit=50):
        with self.connect() as db:
            rows = db.execute(
                'SELECT id, location, text FROM chunks WHERE document_id=? ORDER BY id ASC LIMIT ?',
                (doc_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def courses(self):
        return sorted({d['course'] for d in self.documents()})

    def catalog(self, course='全部课程', limit=25):
        docs = self.documents(course)[:limit]
        return [
            {
                'id': d['id'][:12],
                'name': d['name'],
                'course': d['course'],
                'chunks': d['chunks'],
                'keywords': d.get('keywords') or '',
                'summary': (d.get('summary') or '')[:140],
            }
            for d in docs
        ]

    def read_neighbor_chunks(self, doc_id, chunk_id, radius=1):
        radius = max(0, min(3, int(radius)))
        with self.connect() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    'SELECT c.id, c.document_id, c.location, c.text, d.name, d.path, d.course '
                    'FROM chunks c JOIN documents d ON c.document_id=d.id '
                    'WHERE c.document_id=? ORDER BY c.id ASC',
                    (doc_id,),
                ).fetchall()
            ]
        if not rows:
            return []
        idx = next((i for i, r in enumerate(rows) if r['id'] == chunk_id), None)
        if idx is None:
            return rows[: 2 * radius + 1]
        start = max(0, idx - radius)
        end = min(len(rows), idx + radius + 1)
        return rows[start:end]

    def merge_location_text(self, doc_id, location, max_chars=2600):
        """Merge all chunks from the same page/location cleanly without overlap duplication."""
        with self.connect() as db:
            rows = db.execute(
                'SELECT text FROM chunks WHERE document_id=? AND location=? ORDER BY id ASC',
                (doc_id, str(location)),
            ).fetchall()
        if not rows:
            return ''
        if len(rows) == 1:
            return rows[0]['text'][:max_chars]
        merged = rows[0]['text']
        for row in rows[1:]:
            nxt = row['text']
            trimmed = False
            max_ov = min(220, len(merged), len(nxt))
            for ov in range(max_ov, 15, -1):
                if merged.endswith(nxt[:ov]):
                    merged += nxt[ov:]
                    trimmed = True
                    break
            if not trimmed:
                merged += '\n' + nxt
            if len(merged) >= max_chars:
                break
        return merged[:max_chars]

    def remove(self, doc_id):
        with self.connect() as db:
            db.execute('DELETE FROM documents WHERE id=?', (doc_id,))

    def add_note(self, title, content, course, ollama, progress=lambda _: None, cancel=None):
        """Directly index a plain-text / Markdown note into the knowledge base."""
        title = (title or '未命名笔记').strip()
        if not title.lower().endswith('.md'):
            title += '.md'
        safe_name = re.sub(r'[\\/:*?"<>|]+', '_', title)
        notes_dir = DATA / 'notes'
        notes_dir.mkdir(parents=True, exist_ok=True)
        note_path = notes_dir / safe_name
        note_path.write_text(content.strip(), encoding='utf-8')
        return self.import_file(note_path, course, ollama, progress=progress, cancel=cancel)

    def import_file(self, path, course, ollama, progress=lambda _: None, cancel=None, unload=True):
        path = Path(path).resolve()
        with path.open('rb') as source:
            raw_hash = hashlib.file_digest(source, 'sha256').hexdigest()
        doc_id = hashlib.sha256((raw_hash + '|' + course).encode()).hexdigest()
        chunks = []
        for location, text in extract_pages(path, progress, cancel):
            for part in split_text(text):
                chunks.append((str(location), part))
        if not chunks:
            raise ValueError('未提取到文字。图示型课件请转为 PDF，或直接截图提问。')
        checked(cancel)
        progress('提炼知识卡片与关键词…')
        summary, keywords, char_count = extract_metadata(chunks, path.name)
        vectors, semantic_error = [], ''
        try:
            for start in range(0, len(chunks), 12):
                checked(cancel)
                progress(f'建立语义向量索引 {min(start + 12, len(chunks))}/{len(chunks)}')
                vectors.extend(_embed_texts(ollama, [p[1] for p in chunks[start:start + 12]], gpu=True))
        except Cancelled:
            raise
        except Exception as exc:
            vectors = []
            semantic_error = f'语义模型不可用，已建立关键词索引（{type(exc).__name__}）'
        finally:
            if unload and vectors and hasattr(ollama, 'unload_embed'):
                ollama.unload_embed()
        target_dir = DATA / 'documents' / doc_id[:16]
        target_dir.mkdir(parents=True, exist_ok=True)
        stored = target_dir / path.name
        if path != stored:
            shutil.copy2(path, stored)
        checked(cancel)
        with self.connect() as db:
            db.execute(
                'INSERT OR REPLACE INTO documents(id,name,path,course,imported,summary,keywords,char_count) '
                'VALUES (?,?,?,?,?,?,?,?)',
                (doc_id, path.name, str(stored), course, time.time(), summary, keywords, char_count),
            )
            db.execute('DELETE FROM chunks WHERE document_id=?', (doc_id,))
            db.executemany(
                'INSERT INTO chunks(document_id,location,text,vector,embedding_model) VALUES (?,?,?,?,?)',
                [
                    (
                        doc_id,
                        loc,
                        text,
                        vectors[i].astype(np.float32).tobytes() if vectors else None,
                        ollama.settings['embed_model'] if vectors else None,
                    )
                    for i, (loc, text) in enumerate(chunks)
                ],
            )
        return {'name': path.name, 'chunks': len(chunks), 'keywords': keywords, 'summary': summary, 'warning': semantic_error}

    def search(self, query, ollama, course='全部课程', limit=4, dedupe_page=True):
        filter_course = course if course and course not in ('全部课程', '全部资料') else None
        with self.connect() as db:
            sql = 'SELECT c.*, d.name, d.path, d.course, d.keywords FROM chunks c JOIN documents d ON c.document_id=d.id'
            rows = [
                dict(r)
                for r in db.execute(
                    sql + (' WHERE d.course=?' if filter_course else ''),
                    (filter_course,) if filter_course else (),
                )
            ]
        if not rows:
            return [], ''
        query_terms = set(terms(query))
        tokenized = [terms(r['text'] + ' ' + r['name'] + ' ' + (r.get('keywords') or '')) for r in rows]
        df = {t: sum(t in ts for ts in tokenized) for t in query_terms}
        avg_len = sum(map(len, tokenized)) / max(len(rows), 1)

        qv, warning = None, ''
        embed_model = ollama.settings['embed_model']
        vec_indices = [i for i, r in enumerate(rows) if r['vector'] is not None and r['embedding_model'] == embed_model]
        semantic_scores = np.zeros(len(rows), dtype=np.float32)
        if vec_indices:
            try:
                qv = _embed_texts(
                    ollama,
                    ['Instruct: Retrieve relevant knowledge base material for this question.\nQuery: ' + query[:1500]],
                    gpu=False,
                )[0]
                mat = []
                valid_pos = []
                for idx in vec_indices:
                    vec = np.frombuffer(rows[idx]['vector'], dtype=np.float32)
                    if len(vec) == len(qv):
                        mat.append(vec)
                        valid_pos.append(idx)
                if mat:
                    sims = np.asarray(mat, dtype=np.float32) @ qv
                    for pos, sim in zip(valid_pos, sims):
                        semantic_scores[pos] = float(sim)
            except Exception as exc:
                warning = f'语义检索暂不可用，使用关键词（{type(exc).__name__}）'

        q_scale = max(1.0, math.sqrt(max(len(query_terms), 1)))
        for i, (row, ts) in enumerate(zip(rows, tokenized)):
            lexical = 0.0
            for t in query_terms:
                freq = ts.count(t)
                if freq:
                    idf = math.log(1 + (len(rows) - df[t] + 0.5) / (df[t] + 0.5))
                    lexical += idf * freq * 2.2 / (freq + 1.2 * (0.25 + 0.75 * len(ts) / max(avg_len, 1)))
            semantic = float(semantic_scores[i])
            lex_norm = lexical / q_scale
            row['confidence'] = max(semantic, min(0.95, 1 - math.exp(-lex_norm / 3.0)))
            row['score'] = semantic + 0.30 * math.log1p(lexical)
            row['lexical'] = lexical

        ranked = sorted(
            (r for r in rows if r['lexical'] > 0 or r['score'] > 0.2),
            key=lambda r: r['score'],
            reverse=True,
        )
        if not dedupe_page:
            results = ranked[:limit]
        else:
            seen_pages = set()
            results = []
            for r in ranked:
                page_key = (r['document_id'], str(r['location']))
                if page_key in seen_pages:
                    continue
                seen_pages.add(page_key)
                results.append(r)
                if len(results) >= limit:
                    break
            for r in results:
                merged = self.merge_location_text(r['document_id'], r['location'])
                if merged:
                    r['text'] = merged
        for r in results:
            r.pop('vector', None)
        return results, warning
