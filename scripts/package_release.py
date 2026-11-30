"""Create a source snapshot and a clean portable package, never from personal app/."""
from pathlib import Path
import argparse
import hashlib
import importlib.metadata as metadata
import json
import shutil
import subprocess
import tomllib
import zipfile
from packaging.requirements import Requirement
ROOT=Path(__file__).resolve().parent.parent


def collect_notices(destination):
    destination.mkdir(parents=True,exist_ok=True)
    pending=['PySide6-Essentials','requests','PyMuPDF','python-pptx','python-docx',
             'rapidocr_onnxruntime','numpy','Pillow','Markdown','Pygments','setuptools','psutil','pyinstaller']
    seen=set(); manifest=[]
    while pending:
        name=pending.pop()
        try: dist=metadata.distribution(name)
        except metadata.PackageNotFoundError: continue
        key=dist.metadata['Name'].casefold().replace('_','-')
        if key in seen: continue
        seen.add(key)
        manifest.append({'name':dist.metadata['Name'],'version':dist.version,
            'license':dist.metadata.get('License-Expression') or dist.metadata.get('License',''),
            'project_urls':dist.metadata.get_all('Project-URL') or []})
        for requirement in dist.requires or []:
            req=Requirement(requirement)
            if req.marker is None or req.marker.evaluate({'extra':''}): pending.append(req.name)
        for file in dist.files or []:
            if any(part.lower().startswith(('license','copying','notice','copyright')) for part in file.parts):
                source=Path(dist.locate_file(file))
                if source.is_file():
                    # Keep the wheel's original path beneath a package-specific folder.
                    target=destination/key/str(file).replace('../','_parent_/')
                    if not target.resolve().is_relative_to(destination.resolve()): raise RuntimeError('Invalid notice path')
                    target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
    (destination/'dependencies.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    version=tomllib.loads((ROOT/'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,default=ROOT/f'releases/{version}')
    args=parser.parse_args(); out=args.output.resolve(); out.mkdir(parents=True,exist_ok=True)
    dirty=subprocess.check_output(['git','status','--porcelain','--untracked-files=normal'],cwd=ROOT,text=True)
    if dirty.strip(): raise RuntimeError('Commit the reviewed source before packaging.')
    commit=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    source=out/f'Chengyan-v{version}-source.zip'
    subprocess.run(['git','archive','--format=zip','--prefix=Chengyan/',f'--output={source}','HEAD'],cwd=ROOT,check=True)
    package=ROOT/'build/package/Chengyan'
    if not (package/'Chengyan.exe').exists(): raise RuntimeError('Build the app first.')
    # Only EXE + _internal from the build folder; never copy runtime data, settings or logs.
    staging=ROOT/'build/release-notices'; collect_notices(staging)
    portable=out/f'Chengyan-v{version}-windows-x64.zip'
    with zipfile.ZipFile(portable,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        archive.write(package/'Chengyan.exe','Chengyan/Chengyan.exe')
        for path in (package/'_internal').rglob('*'):
            if path.is_file(): archive.write(path,'Chengyan/'+path.relative_to(package).as_posix())
        for name in ('README.md','LICENSE','THIRD_PARTY_NOTICES.md','CHANGELOG.md'):
            archive.write(ROOT/name,'Chengyan/'+name)
        for path in (ROOT/'assets').glob('*-preview.png'):
            archive.write(path,'Chengyan/assets/'+path.name)
        for path in (ROOT/'docs').rglob('*'):
            if path.is_file(): archive.write(path,'Chengyan/docs/'+path.relative_to(ROOT/'docs').as_posix())
        for path in (ROOT/'licenses').rglob('*'):
            if path.is_file(): archive.write(path,'Chengyan/licenses/'+path.relative_to(ROOT/'licenses').as_posix())
        for path in staging.rglob('*'):
            if path.is_file(): archive.write(path,'Chengyan/third-party-licenses/'+path.relative_to(staging).as_posix())
        archive.write(source,'Chengyan/source/'+source.name)
        archive.writestr('Chengyan/source/COMMIT.txt',commit+'\n')
    hashes={}
    for path in (source,portable):
        with path.open('rb') as file: digest=hashlib.file_digest(file,'sha256').hexdigest()
        hashes[path.name]=digest; print(f'{path.name}: {path.stat().st_size/1e6:.1f} MB',flush=True)
    (out/'SHA256SUMS.txt').write_text(''.join(f'{v}  {k}\n' for k,v in hashes.items()),encoding='ascii')
    (out/'release.json').write_text(json.dumps({'version':version,'commit':commit,'sha256':hashes,
        'includes_private_data':False,'includes_model_weights':False,'includes_runtime':False},indent=2),encoding='utf-8')


if __name__=='__main__': main()
