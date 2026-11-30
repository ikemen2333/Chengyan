"""Explicitly COPY a stopped portable installation into the persistent installed profile.

Never removes the source. Existing destination data is refused, not overwritten.
"""
from pathlib import Path
from contextlib import closing
import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import uuid
import psutil


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def migrate(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if destination == source or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise RuntimeError('Source and destination must be separate directories')
    if not (source/'data/library.sqlite3').is_file():
        raise RuntimeError('Source library is missing')
    for process in psutil.process_iter(['exe']):
        try:
            executable = process.info['exe']
            if executable and Path(executable).resolve().is_relative_to(source):
                raise RuntimeError('Close the portable application and its model service first')
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            continue
    for name in ('data', 'runtime'):
        target = destination/name
        if target.exists() and any(target.iterdir()):
            raise RuntimeError('Destination contains data; refusing to overwrite it')
    destination.mkdir(parents=True, exist_ok=True)
    stage = destination/('migration-'+uuid.uuid4().hex)
    data = stage/'data'
    data.mkdir(parents=True)
    for name in ('models', 'documents'):
        if (source/'data'/name).exists():
            shutil.copytree(source/'data'/name, data/name)
    if (source/'data/settings.json').exists():
        shutil.copy2(source/'data/settings.json', data/'settings.json')
    if (source/'runtime').exists():
        shutil.copytree(source/'runtime', stage/'runtime')
    with closing(sqlite3.connect(str(source/'data/library.sqlite3'))) as original:
        with closing(sqlite3.connect(str(data/'library.sqlite3'))) as copied:
            original.backup(copied)
    with closing(sqlite3.connect(str(data/'library.sqlite3'))) as db, db:
        rows = db.execute('SELECT id,name FROM documents').fetchall()
        for doc_id, name in rows:
            relative = Path('documents')/doc_id[:16]/name
            copied = (data/relative).resolve()
            if not copied.is_relative_to(data.resolve()) or not copied.is_file():
                raise RuntimeError('Copied document is missing or outside the data directory')
            if sha256(copied) != sha256(source/'data'/relative):
                raise RuntimeError('Copied document checksum mismatch')
            db.execute('UPDATE documents SET path=? WHERE id=?', (str(destination/'data'/relative), doc_id))
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Copied database failed integrity check')
        chunks = db.execute('SELECT count(*) FROM chunks').fetchone()[0]
    blobs = 0
    for path in (data/'models/blobs').glob('*'):
        if re.fullmatch(r'sha256-[0-9a-f]{64}', path.name):
            if sha256(path) != path.name[7:]:
                raise RuntimeError('Copied model blob checksum mismatch')
            blobs += 1
    # Publish only after every document and model blob has been verified.
    for name in ('data', 'runtime'):
        target = destination/name
        if target.exists():
            target.rmdir()  # Empty only; never recursively removes a user's data.
        if (stage/name).exists():
            (stage/name).rename(target)
    stage.rmdir()
    return {'documents': len(rows), 'chunks': chunks, 'verified_model_blobs': blobs,
            'destination': str(destination), 'source_preserved': True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(migrate(args.source, args.destination), ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
