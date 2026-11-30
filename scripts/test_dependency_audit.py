import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

import dependency_audit as audit

REQUIREMENTS = '''\
-r requirements-base.txt
--extra-index-url https://download.pytorch.org/whl/cu124

# A comment that ends with a backslash must not swallow the next line \\
Django==5.2.19 \\
    --hash=sha256:aaaa \\
    --hash=sha256:bbbb
psycopg[binary]==3.3.9  # inline comment
pycairo==1.29.2; sys_platform == "win32"
tzdata==2026.6 ; sys_platform == "win32" \\
    --hash=sha256:cccc
torch==2.6.0+cu124
pydantic_core == 2.50.5
'''
LOCK = json.dumps({'lockfileVersion': 3, 'packages': {
    '': {'name': 'checks', 'version': '1.0.0', 'devDependencies': {'eslint': '10.15.0'}},
    'node_modules/eslint': {'version': '10.15.0'},
    'node_modules/@eslint/js': {'version': '10.0.1'},
    'node_modules/a/node_modules/b': {'version': '1.2.3'},
    'node_modules/alias': {'name': 'real', 'version': '2.0.0'},
    'node_modules/linked': {'resolved': 'packages/linked', 'link': True},
    'packages/linked': {'version': '0.0.1'},
}})


class FakeOSV:
    """Offline stand-in for post_json; advisories maps (name, version) to pages of advisory ids."""

    def __init__(self, advisories=None):
        self.advisories = advisories or {}
        self.requests = []

    def __call__(self, url, payload):
        self.requests.append(payload['queries'])
        results = []
        for query in payload['queries']:
            pages = self.advisories.get((query['package']['name'], query['version']), [[]])
            page = int(query.get('page_token', 0))
            result = {'vulns': [{'id': advisory} for advisory in pages[page]]} if pages[page] else {}
            if page + 1 < len(pages):
                result['next_page_token'] = str(page + 1)
            results.append(result)
        return {'results': results}


class ParsingTests(unittest.TestCase):
    def test_requirement_forms(self):
        self.assertEqual(audit.parse_requirements(REQUIREMENTS), [
            ('Django', '5.2.19'), ('psycopg', '3.3.9'), ('pycairo', '1.29.2'),
            ('tzdata', '2026.6'), ('torch', '2.6.0+cu124'), ('pydantic_core', '2.50.5')])

    def test_requirement_that_is_not_an_exact_pin_is_an_error(self):
        for line in ['requests>=2.0', 'requests', 'requests==2.*', 'requests==2.33.1,!=2.33.0',
                     'requests @ https://example.org/requests.whl', 'requests==2.33.1 \\']:
            with self.subTest(line=line), self.assertRaises(ValueError):
                audit.parse_requirements(line)

    def test_package_lock_skips_root_links_and_local_folders(self):
        self.assertEqual(audit.parse_package_lock(LOCK), [
            ('eslint', '10.15.0'), ('@eslint/js', '10.0.1'), ('b', '1.2.3'), ('real', '2.0.0')])

    def test_package_lock_without_packages_map_is_an_error(self):
        for text in ['{"lockfileVersion": 1, "dependencies": {}}', '[]', '{not json']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                audit.parse_package_lock(text)

    def test_osv_key_normalises_pypi_only(self):
        self.assertEqual(audit.osv_key('PyPI', 'Pydantic_Core', '2.6.0+cu124'), ('PyPI', 'pydantic-core', '2.6.0'))
        self.assertEqual(audit.osv_key('npm', '@eslint/js', '10.0.1'), ('npm', '@eslint/js', '10.0.1'))


class QueryTests(unittest.TestCase):
    def test_batches_stay_within_the_limit_and_keep_order(self):
        keys = [('npm', f'package-{number}', '1.0.0') for number in range(2 * audit.BATCH + 1)]
        post = FakeOSV({('package-0', '1.0.0'): [['GHSA-first']], (keys[-1][1], '1.0.0'): [['GHSA-last']]})
        ids = audit.query_osv(keys, post)
        self.assertEqual([len(request) for request in post.requests], [audit.BATCH, audit.BATCH, 1])
        self.assertEqual((ids[0], ids[-1], len(ids)), (['GHSA-first'], ['GHSA-last'], len(keys)))
        self.assertFalse(any(ids[1:-1]))

    def test_pagination_token_is_followed_only_for_the_paged_query(self):
        post = FakeOSV({('lodash', '4.17.0'): [['GHSA-one'], [], ['GHSA-two']]})
        ids = audit.query_osv([('npm', 'left-pad', '1.0.0'), ('npm', 'lodash', '4.17.0')], post)
        self.assertEqual(ids, [[], ['GHSA-one', 'GHSA-two']])
        self.assertEqual(post.requests[1:], [
            [{'package': {'ecosystem': 'npm', 'name': 'lodash'}, 'version': '4.17.0', 'page_token': token}]
            for token in ('1', '2')])


class ExitCodeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.names = []
        self.write('app/requirements.lock', REQUIREMENTS)
        self.write('tools/requirements-ci.txt', 'Django==5.2.19\n')
        self.write('package-lock.json', LOCK)
        self.write('notes.txt', 'not a requirement file\n')

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        self.names.append(name)

    def run_main(self, post):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = audit.main(self.root, self.names, post)
        return code, buffer.getvalue()

    def test_clean_audit_exits_zero_and_queries_each_package_once(self):
        post = FakeOSV()
        code, output = self.run_main(post)
        self.assertEqual(code, 0)
        self.assertIn('0 of 11 pins in 3 files', output)
        queried = [(query['package']['ecosystem'], query['package']['name'], query['version'])
                   for query in post.requests[0]]
        self.assertEqual(len(queried), 10)
        self.assertEqual(queried.count(('PyPI', 'django', '5.2.19')), 1)
        self.assertIn(('PyPI', 'torch', '2.6.0'), queried)
        self.assertIn(('npm', '@eslint/js', '10.0.1'), queried)

    def test_advisories_exit_one_and_name_file_version_and_ids(self):
        code, output = self.run_main(FakeOSV({('torch', '2.6.0'): [['GHSA-torch', 'PYSEC-torch']],
                                              ('django', '5.2.19'): [['GHSA-django']],
                                              ('real', '2.0.0'): [['GHSA-npm']]}))
        self.assertEqual(code, 1)
        for line in ['app/requirements.lock: torch 2.6.0+cu124 (PyPI): GHSA-torch, PYSEC-torch',
                     'app/requirements.lock: Django 5.2.19 (PyPI): GHSA-django',
                     'tools/requirements-ci.txt: Django 5.2.19 (PyPI): GHSA-django',
                     'package-lock.json: real 2.0.0 (npm): GHSA-npm',
                     '4 of 11 pins in 3 files']:
            self.assertIn(line, output)

    def test_unreachable_or_inconsistent_api_exits_two(self):
        def offline(url, payload):
            raise urllib.error.URLError('simulated outage')

        for post, reason in [(offline, 'simulated outage'),
                             (lambda url, payload: {'results': []}, 'OSV answered 0 of 10 queries'),
                             (lambda url, payload: {'message': 'bad request'}, 'KeyError')]:
            code, output = self.run_main(post)
            self.assertEqual(code, 2)
            self.assertIn(reason, output)

    def test_unparsable_file_exits_two_without_querying(self):
        for name, text in [('worker/requirements.txt', 'requests>=2.0\n'), ('web/package-lock.json', '{')]:
            with self.subTest(name=name):
                self.write(name, text)
                post = FakeOSV()
                code, output = self.run_main(post)
                self.names.pop()
                self.assertEqual(code, 2)
                self.assertIn(name, output)
                self.assertEqual(post.requests, [])

    def test_missing_file_or_no_pins_exits_two(self):
        self.names = ['notes.txt']
        self.assertEqual(self.run_main(FakeOSV())[0], 2)
        self.names = ['gone/requirements.txt']
        self.assertEqual(self.run_main(FakeOSV())[0], 2)


if __name__ == '__main__':
    unittest.main()
