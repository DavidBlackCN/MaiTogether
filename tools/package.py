"""Create a source-only install bundle; never include an instance's configuration or data."""
from pathlib import Path
import argparse
import hashlib
from community_source import copy_reviewed
import json
import shutil
import subprocess
import zipfile
from build import CONTROL,build,git,hashes

FINANCE = ('maibot-expenses-summary-plugin', 'maibot-api-balance-plugin')


def finance_files(folder):
    files = ['plugin.py', '_manifest.json', 'finance_runtime.py', 'README.md', 'LICENSE', 'UPDATE_NOTES.md',
             'config.example.toml']
    if folder == FINANCE[0]:
        return files + ['usage.py', 'image/财报.png']
    if folder == FINANCE[1]:
        return files + ['libs/__init__.py', 'libs/config.py', 'libs/providers.py', 'image/余额.png']
    raise ValueError('Unknown finance plugin')


def tracked_files(source):
    # NUL separation preserves Chinese names, spaces and Git's quotePath settings.
    return [name for name in git(source,'ls-files','-z').decode('utf-8').split('\0') if name]


def copy_files(source,target,names):
    for name in names:
        path=Path(name)
        if any(x in ('.git','.github','tests','tools','ecosystem','__pycache__','data','logs','.pytest_cache') for x in path.parts):continue
        if path.name in ('config.toml','requirements-dev.txt','pytest.ini') or path.suffix in ('.pyc','.db','.sqlite3','.log'):continue
        dest=target/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source/path,dest)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--finance', action='store_true', help='Include the two finance plugins from clean local checkouts')
    p.add_argument('--host-source',type=Path,help='Official Host Git checkout containing the locked commit')
    p.add_argument('--adapter-source',type=Path,help='Official adapter Git checkout containing the locked commit')
    p.add_argument('--maiwork-source',type=Path,help='Include original MaiWork from the reviewed checkout')
    p.add_argument('--maiweave-source',type=Path,help='Include the reviewed MaiWeave source')
    a=p.parse_args()
    root=a.workspace.resolve();out=a.output.resolve()
    baseline=json.loads((CONTROL/'baseline.json').read_text(encoding='utf-8'))
    archive=out.with_name(out.name+'.zip')
    if out.exists() or archive.exists():raise ValueError('Delivery output must not exist')
    out.mkdir(parents=True)
    for kind,prefix in [('host','Host'),('adapter','QQ-Adapter')]:
        folder=prefix+'-'+baseline[kind]['tag'].removeprefix('v')
        source=getattr(a,kind+'_source') or root/'.implementation/vendor'/folder
        build(source,kind,out/kind)
    pins={}
    core=('maibot-maiIdentity-plugin','maibot-maihush-plugin')
    for folder in core + (FINANCE if a.finance else ()):
        source=root/folder
        if git(source,'status','--porcelain').strip(): raise RuntimeError('Uncommitted source: '+folder)
        names=tracked_files(source)
        if folder in FINANCE:
            expected = finance_files(folder)
            if set(expected) - set(names):
                raise RuntimeError('Missing finance source: '+folder)
            names = expected
        copy_files(source,out/'plugins'/folder,names)
        pins[folder]={'commit':git(source,'rev-parse','HEAD').decode().strip(),
                      'version':json.loads((source/'_manifest.json').read_text(encoding='utf-8'))['version']}
    for name, source in [('MaiWeave', a.maiweave_source), ('MaiWork', a.maiwork_source)]:
        if source:
            pins[name] = copy_reviewed(source, name, out / 'plugins' / name)
    shutil.copytree(CONTROL,out/'maintenance',ignore=shutil.ignore_patterns('__pycache__','*.pyc','.git','.pytest_cache'))
    (out/'core-versions.json').write_text(json.dumps(pins,indent=2)+'\n',encoding='utf-8')
    version=json.loads((CONTROL/'baseline.json').read_text(encoding='utf-8'))['adaptation_version']
    (out/'README.md').write_text(f'# MaiTogether {version}\n\n'
        + ('费用与余额插件已包含，见[授权与配置](maintenance/docs/plugins/finance.md)。\n\n' if a.finance else '')
        + ('包内包含 MaiWeave，设置见 [插件说明](maintenance/docs/plugins/maiweave.md)。\n\n' if a.maiweave_source else 'MaiWeave 请按[插件说明](maintenance/docs/plugins/maiweave.md)另行安装。\n\n') +
        f'`host/` 为组装后的 Host {baseline["host"]["tag"]}；将 `plugins/` 中的插件及 `adapter/` 连接器安装到所选 Bot 实例的插件目录，同一插件仅保留一份。\n\n'
        f'安装步骤和账号、群号设置见 [安装说明](maintenance/docs/setup.md#从成品包安装)。SDK 使用 {baseline["sdk"]["tag"]}，详见 maintenance/baseline.json。\n\n'
        '本包不含运行配置、账号、数据库或 Python 环境，请保留实例中的原有文件。\n',encoding='utf-8')
    manifest=hashes(out)
    (out/'SHA256SUMS.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for file in sorted(out.rglob('*')):
            if file.is_file():z.write(file,out.name+'/'+file.relative_to(out).as_posix())
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name,digest in manifest.items():
            assert hashlib.sha256(z.read(out.name+'/'+name)).hexdigest()==digest
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix('.zip.sha256').write_text(digest+'  '+archive.name+'\n',encoding='ascii')
    print(json.dumps({'archive':str(archive),'files':len(manifest),'sha256':digest,'core':pins},ensure_ascii=False))


if __name__=='__main__':main()
