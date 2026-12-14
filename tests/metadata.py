"""Check the Galaxy metadata and release file list, optionally against a built tarball."""
from email.utils import parseaddr
import json
from pathlib import Path
import re
import sys
import tarfile

from distlib.manifest import Manifest
import yaml

root = Path(__file__).resolve().parents[1]
metadata = yaml.safe_load((root / 'galaxy.yml').read_text())
name = metadata['namespace'] + '.' + metadata['name']
for key in ('namespace', 'name'):
    assert re.fullmatch(r'[a-z][a-z0-9_]*', metadata[key]) and '__' not in metadata[key]
assert re.fullmatch(r'\d+\.\d+\.\d+', metadata['version'])
assert metadata['license'] == ['MIT']
assert metadata['authors']
for author in metadata['authors']:
    full_name, email = parseaddr(author)
    assert full_name and full_name in (root / 'LICENSE').read_text()
    for doc in ('AUTHORS.md', 'README.md'):
        content = (root / doc).read_text()
        assert full_name in content and f'mailto:{email}' in content
        assert metadata['homepage'] in content and name in content
requirements = yaml.safe_load((root / 'requirements.yml').read_text())
assert {entry['name'] for entry in requirements['collections']} == set(metadata['dependencies'])
play = yaml.safe_load((root / 'playbooks/harden.yml').read_text())[0]
assert play['roles'] == [name + '.linux_hardening']
assert yaml.safe_load((root / 'meta/runtime.yml').read_text())['requires_ansible']
manifest = Manifest(str(root))
assert metadata['manifest']['omit_default_directives']
for directive in metadata['manifest']['directives']:
    manifest.process_directive(directive)
files = {Path(path).relative_to(root).as_posix() for path in manifest.files}
expected = {'README.md', 'AUTHORS.md', 'LICENSE', 'CHANGELOG.md', 'meta/runtime.yml',
            'playbooks/harden.yml', 'inventory.example.yml'}
expected |= {p.relative_to(root).as_posix() for p in (root / 'roles/linux_hardening').rglob('*')
             if p.suffix in ('.md', '.j2', '.yml')}
assert files == expected, files ^ expected
if len(sys.argv) > 1:
    with tarfile.open(sys.argv[1]) as archive:
        actual = {entry.name for entry in archive if not entry.isdir()}
        assert actual == expected | {'MANIFEST.json', 'FILES.json'}, actual ^ expected
        info = json.load(archive.extractfile('MANIFEST.json'))['collection_info']
        for field in ('namespace', 'name', 'version', 'authors', 'homepage', 'license', 'dependencies'):
            assert info[field] == metadata[field], field
print(f"{name} {metadata['version']} metadata and {len(files)} source files verified")
