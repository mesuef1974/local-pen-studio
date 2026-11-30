"""Check every pinned Python and npm package of the repository against the OSV database.

Exit code: 0 no known advisory, 1 advisories found, 2 the audit itself failed.
Only package names and versions leave the machine, to api.osv.dev.
"""
import json
import re
import subprocess
import urllib.request
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
OSV_URL = 'https://api.osv.dev/v1/querybatch'
BATCH = 1000  # OSV rejects a request that carries more queries.
REQUIREMENTS = re.compile(r'requirements.*\.(txt|lock)')
PIN = re.compile(r'([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*==\s*([A-Za-z0-9][A-Za-z0-9._!+-]*)')


def parse_requirements(text):
    """Return (name, version) for each requirement; one that is not an exact pin is an error."""
    lines = [re.sub(r'(^|\s)#.*', '', line).rstrip() for line in text.splitlines()]
    pins = []
    # Hash-pinned entries continue over several lines; the hashes and the marker are not needed.
    for line in '\n'.join(lines).replace('\\\n', ' ').split('\n'):
        requirement = re.split(r'\s--|;', line)[0].strip()
        if not requirement or requirement.startswith('-'):  # blank, or a pip option such as -r
            continue
        match = PIN.fullmatch(requirement)
        if not match:
            raise ValueError(f'not an exact pin: {requirement}')
        pins.append(match.groups())
    return pins


def parse_package_lock(text):
    """Return (name, version) for each installed package of an npm lockfile (v2 or v3)."""
    lock = json.loads(text)
    packages = lock.get('packages') if isinstance(lock, dict) else None
    if not isinstance(packages, dict):
        raise ValueError('no "packages" map; lockfile v2 or v3 expected')
    # Installed packages live under node_modules; the root project and links carry no version.
    return [(entry.get('name') or path.rpartition('node_modules/')[2], entry['version'])
            for path, entry in packages.items() if 'node_modules/' in path and entry.get('version')]


def collect(root, names):
    """Return (ecosystem, name, version, file) for every pin in the requirement and lock files."""
    found = []
    for name in sorted(names):
        base = PurePosixPath(name).name
        if base == 'package-lock.json':
            ecosystem, parse = 'npm', parse_package_lock
        elif REQUIREMENTS.fullmatch(base):
            ecosystem, parse = 'PyPI', parse_requirements
        else:
            continue
        try:
            pins = parse((root / name).read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            raise ValueError(f'{name}: {error}') from error
        found += [(ecosystem, package, version, name) for package, version in pins]
    return found


def osv_key(ecosystem, name, version):
    """The identity OSV knows: PyPI names are normalised and carry no local label such as +cu124."""
    if ecosystem == 'PyPI':
        return ecosystem, re.sub(r'[-_.]+', '-', name).lower(), version.split('+')[0]
    return ecosystem, name, version


def post_json(url, payload):
    """The only network call: POST a JSON document and return the decoded JSON answer."""
    request = urllib.request.Request(url, json.dumps(payload).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def query_osv(keys, post):
    """Return the advisory ids of each (ecosystem, name, version) key, in the order given."""
    ids = [set() for _ in keys]
    pending = [(index, {'package': {'ecosystem': ecosystem, 'name': name}, 'version': version})
               for index, (ecosystem, name, version) in enumerate(keys)]
    while pending:
        batch, pending = pending[:BATCH], pending[BATCH:]
        results = post(OSV_URL, {'queries': [query for _, query in batch]})['results']
        if len(results) != len(batch):
            raise ValueError(f'OSV answered {len(results)} of {len(batch)} queries')
        for (index, query), result in zip(batch, results):
            ids[index].update(vuln['id'] for vuln in result.get('vulns', []))
            if result.get('next_page_token'):  # a long answer is paged; ask again for the rest
                pending.append((index, {**query, 'page_token': result['next_page_token']}))
    return [sorted(found) for found in ids]


def audit(root, names, post):
    """Print each pin that has a known advisory; return 1 when there is one, otherwise 0."""
    pins = collect(root, names)
    if not pins:
        raise ValueError('no pinned package found')
    keys = sorted({osv_key(*pin[:3]) for pin in pins})
    advisories = dict(zip(keys, query_osv(keys, post)))
    vulnerable = 0
    for ecosystem, name, version, file in pins:
        ids = advisories[osv_key(ecosystem, name, version)]
        if ids:
            vulnerable += 1
            print(f'{file}: {name} {version} ({ecosystem}): {", ".join(ids)}')
    files = len({pin[3] for pin in pins})
    print(f'{vulnerable} of {len(pins)} pins in {files} files have a known OSV advisory '
          f'({len(keys)} distinct packages queried).')
    return 1 if vulnerable else 0


def main(root=ROOT, names=None, post=post_json):
    """Audit the tracked files of the repository and return the exit code."""
    try:
        if names is None:
            names = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root).decode().split('\0')
        return audit(root, names, post)
    except Exception as error:  # Whatever broke, an audit that did not finish must never read as clean.
        print(f'Dependency audit failed: {type(error).__name__}: {error}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
