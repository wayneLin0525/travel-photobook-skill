"""Installer mechanics with a tiny shell stub, never a real photo/model result."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest

from photobook.runtime import platform_tag

pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='POSIX launcher test; Windows launcher runs in runtime CI')
ROOT=Path(__file__).resolve().parents[1]


def setup(tmp_path):
    skill=tmp_path/'技能 空格';(skill/'scripts').mkdir(parents=True)
    script=skill/'scripts/photobook.sh';shutil.copy2(ROOT/'skills/travel-photobook/scripts/photobook.sh',script)
    env=dict(os.environ,PHOTOBOOK_CACHE=str(tmp_path/'cache'),PHOTOBOOK_ALLOW_LOCAL_RELEASE='1',PATH='/usr/bin:/bin')
    env.pop('PHOTOBOOK_ENGINE',None)
    return skill,script,env


def test_installer_does_not_claim_ready_without_release(tmp_path):
    _,script,env=setup(tmp_path)
    result=subprocess.run(['/bin/sh',str(script),'doctor'],env=env,capture_output=True,text=True)
    assert result.returncode!=0 and '尚未配置' in result.stderr


@pytest.mark.parametrize('manifest_prefix', ['assets/runtime/', 'scripts/runtime-'])
def test_native_bootstrap_and_cached_reuse_without_python(tmp_path, manifest_prefix):
    skill,script,env=setup(tmp_path)
    archive=tmp_path/'runtime.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('photobook-engine/photobook-engine','#!/bin/sh\nprintf \'{"state":"READY","fixture":true}\\n\'\n')
    prefix=skill/(manifest_prefix+platform_tag());prefix.parent.mkdir(parents=True,exist_ok=True)
    prefix.with_suffix('.url').write_text(archive.as_uri())
    prefix.with_suffix('.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest())
    result=subprocess.run(['/bin/sh',str(script),'doctor'],env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    assert json.loads(result.stdout)==dict(state='READY',fixture=True)
    archive.unlink()
    result=subprocess.run(['/bin/sh',str(script),'doctor'],env=env,capture_output=True,text=True)
    assert result.returncode==0 and json.loads(result.stdout)['fixture']


def test_hash_failure_never_executes_or_keeps_partial_install(tmp_path):
    skill,script,env=setup(tmp_path)
    archive=tmp_path/'bad.zip';archive.write_bytes(b'wrong file')
    prefix=skill/'assets/runtime'/platform_tag();prefix.parent.mkdir(parents=True)
    prefix.with_suffix('.url').write_text(archive.as_uri());prefix.with_suffix('.sha256').write_text('0'*64)
    result=subprocess.run(['/bin/sh',str(script),'doctor'],env=env,capture_output=True,text=True)
    assert result.returncode!=0 and '校验失败' in result.stderr
    assert not list(Path(env['PHOTOBOOK_CACHE']).rglob('.ready'))
    assert not list(Path(env['PHOTOBOOK_CACHE']).rglob('.install-*'))


def mock_mac(tmp_path, env, *, arch='arm64', version='13.6.1', translated=False):
    commands = tmp_path / 'bin'
    commands.mkdir()
    for name, body in {
        'uname': f'case "$1" in -s) echo Darwin;; -m) echo {arch};; esac',
        'sw_vers': f'echo {version}',
        'sysctl': 'echo 1' if translated else 'echo 0',
    }.items():
        stub = commands / name
        stub.write_text('#!/bin/sh\n' + body + '\n')
        stub.chmod(0o755)
    env['PATH'] = str(commands) + ':/usr/bin:/bin'


@pytest.mark.parametrize('manifest_prefix', ['assets/runtime/', 'scripts/runtime-'])
def test_old_macos_uses_minimum_from_selected_manifest(tmp_path, manifest_prefix):
    skill, script, env = setup(tmp_path)
    mock_mac(tmp_path, env)
    prefix = skill / (manifest_prefix + 'macos-arm64')
    prefix.parent.mkdir(parents=True, exist_ok=True)
    prefix.with_suffix('.url').write_text('https://example.invalid/unused')
    prefix.with_suffix('.sha256').write_text('0' * 64)
    prefix.with_suffix('.minos').write_text('14.0')
    result = subprocess.run(['/bin/sh', str(script), 'doctor'], env=env, capture_output=True, text=True)
    assert result.returncode != 0 and 'macOS 14.0' in result.stderr and '13.6.1' in result.stderr
    assert not Path(env['PHOTOBOOK_CACHE']).exists()


def test_translated_host_uses_ventura_arm_package(tmp_path):
    skill, script, env = setup(tmp_path)
    mock_mac(tmp_path, env, arch='x86_64', translated=True)
    archive = tmp_path / 'ventura.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        z.writestr('photobook-engine/photobook-engine', '#!/bin/sh\necho ventura-arm64\n')
    prefix = skill / 'scripts/runtime-macos-arm64-13'
    prefix.with_suffix('.url').write_text(archive.as_uri())
    prefix.with_suffix('.sha256').write_text(hashlib.sha256(archive.read_bytes()).hexdigest())
    prefix.with_suffix('.minos').write_text('13.0')
    result = subprocess.run(['/bin/sh', str(script), 'doctor'], env=env, capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip() == 'ventura-arm64'
