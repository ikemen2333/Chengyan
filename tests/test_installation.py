from pathlib import Path
import sys,tempfile,unittest
import hashlib,sqlite3
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'scripts'))
from linetutor.paths import storage_root
from migrate_portable_data import migrate


class InstallationPathsTests(unittest.TestCase):
    def test_portable_keeps_its_current_data_location(self):
        with tempfile.TemporaryDirectory() as directory:
            app=Path(directory)/'app'; app.mkdir()
            self.assertEqual(storage_root(app,Path(directory)/'local'),app.resolve())
    def test_installed_profile_survives_removal_of_program_files(self):
        with tempfile.TemporaryDirectory() as directory:
            app=Path(directory)/'program'; app.mkdir(); marker=app/'installed.flag'; marker.touch()
            local=Path(directory)/'local'; persistent=storage_root(app,local)
            self.assertEqual(persistent,local.resolve()/'Programs/ChengyanData')
            persistent.mkdir(parents=True); saved=persistent/'private-note'; saved.write_text('keep')
            marker.unlink(); app.rmdir()
            self.assertTrue(saved.is_file())
    def test_explicit_developer_profile_has_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            app=Path(directory)/'app'; app.mkdir(); (app/'installed.flag').touch()
            override=Path(directory)/'test-profile'
            self.assertEqual(storage_root(app,Path(directory)/'local',override),override.resolve())

    def test_migration_checks_copies_and_rebases_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            source=Path(directory)/'portable'; target=Path(directory)/'profile'
            data=source/'data'; doc=data/'documents/1234567890abcdef/notes.txt'
            doc.parent.mkdir(parents=True); doc.write_text('Sample study notes')
            blobs=data/'models/blobs'; blobs.mkdir(parents=True)
            raw=b'synthetic model'; digest=hashlib.sha256(raw).hexdigest()
            (blobs/('sha256-'+digest)).write_bytes(raw)
            runtime=source/'runtime'; runtime.mkdir(); (runtime/'test.txt').write_text('runtime')
            with closing(sqlite3.connect(data/'library.sqlite3')) as db, db:
                db.executescript('CREATE TABLE documents(id TEXT,name TEXT,path TEXT); CREATE TABLE chunks(id INTEGER);')
                db.execute('INSERT INTO documents VALUES(?,?,?)',('1234567890abcdef0000','notes.txt',str(doc)))
            result=migrate(source,target)
            self.assertEqual(result['documents'],1); self.assertEqual(result['verified_model_blobs'],1)
            with closing(sqlite3.connect(target/'data/library.sqlite3')) as db:
                copied=Path(db.execute('SELECT path FROM documents').fetchone()[0])
            self.assertTrue(copied.is_relative_to(target.resolve())); self.assertEqual(copied.read_bytes(),doc.read_bytes())
            self.assertTrue((target/'runtime/test.txt').is_file()); self.assertTrue(doc.is_file())
            with self.assertRaisesRegex(RuntimeError,'refusing to overwrite'):
                migrate(source,target)


if __name__=='__main__': unittest.main()
