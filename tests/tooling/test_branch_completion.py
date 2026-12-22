"""Exercise the prepared transaction, not just a simulated branch status."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HOOKS = Path(__file__).resolve().parents[2] / '.githooks'
ROADMAP = 'feature/roadmap-4-0-native-architecture'


class CompletionTests(unittest.TestCase):
    def git(self, *args, allowed=True, stdin=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        proc = subprocess.run(['git', *args], cwd=self.root, capture_output=True,
                              text=True, input=stdin, env=env)
        if allowed:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        else:
            self.assertNotEqual(proc.returncode, 0, args)
            self.assertIn('completion:', proc.stderr)
        return proc.stdout.strip()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git('init', '-b', 'develop')
        self.git('config', 'user.name', 'Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('commit', '--allow-empty', '-m', 'test: seed')
        self.base = self.git('rev-parse', 'HEAD')
        self.git('branch', 'main')
        self.git('switch', '-c', 'feature/example')
        self.git('config', 'core.hooksPath', str(HOOKS))
        self.git('commit', '--allow-empty', '-m', 'test: change')
        self.head = self.git('rev-parse', 'HEAD')
        self.git('switch', 'develop')
        self.record = self.root / '.git' / 'completion.json'

    def approve(self, **changes):
        data = dict(action='merge', source='feature/example', head=self.head,
                    target='develop', base=self.base, author='A', reviewer='B',
                    tree=self.git('rev-parse', 'feature/example^{tree}'),
                    approval='owner decision 1', required=['T1'], tasks={'T1': 'PASS'},
                    evidence={'T1': 'test report 1'}, blockers=[], verdict='PASS')
        self.record.write_text(json.dumps(data | changes))

    def test_no_receipt_blocks_fast_forward_and_direct_commit(self):
        self.git('merge', '--ff-only', 'feature/example', allowed=False)
        self.git('commit', '--allow-empty', '-m', 'test: direct', allowed=False)
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)

    def test_linked_main_and_unreviewed_tree(self):
        linked = str(self.root / 'linked')
        self.git('worktree', 'add', linked, 'main')
        self.git('-C', linked, 'merge', '--ff-only', 'feature/example', allowed=False)
        self.assertEqual(self.git('rev-parse', 'main'), self.base)
        self.approve()
        (self.root / 'extra').write_text('not reviewed')
        self.git('add', 'extra')
        tree = self.git('write-tree')
        merge = self.git('commit-tree', tree, '-p', self.base, '-p', self.head, '-m', 'test: extra')
        self.git('update-ref', 'refs/heads/develop', merge, allowed=False)

    def test_pending_tasks_cannot_be_omitted(self):
        self.approve(required=['T1', 'T2'])
        self.git('merge', '--ff-only', 'feature/example', allowed=False)

    def test_ci_checks_ancestry_without_running_pr_code(self):
        workflow = HOOKS.parent / '.github/workflows/branch-completion.yml'
        self.assertTrue(workflow.is_file())
        text = workflow.read_text(encoding='utf-8')
        self.assertNotIn('pull_request_target:', text)
        self.assertIn('persist-credentials: false', text)
        self.assertIn('ref: ${{ github.event.pull_request.base.sha || github.sha }}', text)
        self.assertIn('branches: [feature/branch-completion]', text)
        self.assertIn('branches: [main, develop]', text)
        self.assertIn('python3 -B -m unittest discover -s tests/tooling -v', text)
        script = text.split('run: |\n', 1)[1]

        def check():
            return subprocess.run(['bash', '-c', script], cwd=self.root, capture_output=True,
                                  env={'PATH': os.environ['PATH'], 'BASE_SHA': self.base,
                                       'HEAD_SHA': self.head, 'GIT_CONFIG_GLOBAL': os.devnull})

        ref = 'refs/remotes/origin/' + ROADMAP
        self.assertNotEqual(check().returncode, 0)
        self.git('update-ref', ref, self.base)
        self.assertEqual(check().returncode, 0)
        self.git('update-ref', ref, self.head)
        self.assertNotEqual(check().returncode, 0)

    def test_atomic_source_change(self):
        self.approve()
        self.git('update-ref', '--stdin', allowed=False, stdin=(
            f'update refs/heads/develop {self.head} {self.base}\n'
            f'update refs/heads/feature/example {self.base} {self.head}\n'))
        self.assertEqual(self.git('rev-parse', 'develop'), self.base)

    def test_inherited_git_dir(self):
        with patch.dict(os.environ, GIT_DIR=str(self.root / 'absent')):
            self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)

    def test_reject_incomplete_or_unrelated_approval(self):
        for change in [dict(tasks={}), dict(tasks={'T1': 'pending'}), dict(evidence={}),
                       dict(blockers=['G0']), dict(reviewer='A'), dict(approval=' '),
                       dict(base=self.head), dict(head=self.base), dict(verdict='FAIL'),
                       dict(tree=self.head), dict(tasks={'T1': 'PASS', 'T2': 'PASS'}),
                       dict(target='main'), dict(source='missing'), dict(action='delete')]:
            with self.subTest(change=change):
                self.approve(**change)
                self.git('update-ref', 'refs/heads/develop', self.head, allowed=False)

    def test_approved_ff_does_not_allow_automatic_deletion(self):
        self.approve()
        self.git('merge', '--ff-only', 'feature/example')
        self.git('branch', '-d', 'feature/example', allowed=False)
        self.approve(action='delete', base=self.head, data_checked=True)
        self.git('branch', '-d', 'feature/example')

    def test_delete_requires_integration_and_data_review(self):
        self.approve(action='delete', data_checked=True)
        self.git('update-ref', '-d', 'refs/heads/feature/example', allowed=False)
        self.approve()
        self.git('merge', '--ff-only', 'feature/example')
        self.approve(action='delete', base=self.head)
        self.git('branch', '-d', 'feature/example', allowed=False)

    def test_roadmap_dependency_blocks_even_with_receipt(self):
        self.git('branch', ROADMAP, self.head)
        self.approve()
        self.git('merge', '--ff-only', 'feature/example', allowed=False)

    def test_permanent_refs_never_deleted(self):
        for name in ['main', 'Monarch', 'safety/backup', ROADMAP]:
            if name != 'main':
                self.git('branch', name)
            self.approve(action='delete', source=name, head=self.base, data_checked=True)
            self.git('branch', '-d', name, allowed=False)

    def test_approved_merge_commit(self):
        self.approve()
        self.git('merge', '--no-ff', '-m', 'chore(merge): integrate example', 'feature/example')
        self.assertEqual(self.git('rev-parse', 'HEAD^2'), self.head)

    def test_sync_requires_review_of_the_exact_origin_target(self):
        tree = self.git('rev-parse', 'feature/example^{tree}')
        merged = self.git('commit-tree', tree, '-p', self.base, '-p', self.head,
                          '-m', 'chore(merge): integrate example')
        remote = 'refs/remotes/origin/develop'
        self.git('update-ref', remote, merged)
        self.git('merge', '--ff-only', merged, allowed=False)
        self.approve(action='sync', source='origin/develop', head=self.head)
        self.git('merge', '--ff-only', merged, allowed=False)
        self.approve(action='sync', source='origin/develop', head=merged, tree=tree)
        self.git('update-ref', 'refs/heads/develop', self.head, allowed=False)
        self.git('update-ref', '--stdin', allowed=False, stdin=(
            f'update refs/heads/develop {merged} {self.base}\n'
            f'update {remote} {self.head} {merged}\n'))
        self.git('branch', ROADMAP, self.head)
        self.git('merge', '--ff-only', merged, allowed=False)
        self.git('update-ref', 'refs/remotes/origin/' + ROADMAP, self.base)
        self.git('update-ref', 'refs/heads/' + ROADMAP, self.base)
        grafts = self.root / '.git/info/grafts'
        grafts.write_text('# Nonstandard ancestry metadata\n')
        self.git('merge', '--ff-only', merged, allowed=False)
        grafts.unlink()
        self.git('merge', '--ff-only', merged)
        self.assertEqual(self.git('rev-parse', 'develop'), merged)

    def test_install_runs_tests_from_reviewed_commit_only(self):
        docs = (HOOKS.parent / 'CONTRIBUTING.md').read_text(encoding='utf-8')
        block = docs.split('Instalação em outro clone', 1)[1].split('```bash\n', 1)[1]
        script = block.split('```', 1)[0]
        self.git('switch', 'feature/example')
        tests = self.root / 'tests/tooling'
        tests.mkdir(parents=True)
        (self.root / '.githooks').mkdir()
        for hook in ('commit-msg', 'reference-transaction'):
            (self.root / '.githooks' / hook).write_text('#!/bin/sh\nexit 0\n')
        (tests / 'test_reviewed.py').write_text(
            'import os\nimport unittest\nclass Reviewed(unittest.TestCase):\n'
            '    def test_reviewed(self):\n'
            '        self.assertFalse("GIT_CONFIG_COUNT" in os.environ)\n')
        self.git('add', '.githooks', 'tests')
        self.git('commit', '-m', 'test: add reviewed inputs')
        (tests / 'test_untracked.py').write_text('raise AssertionError("untracked test ran")\n')
        (self.root / '.git/info/attributes').write_text('tests/tooling/test_reviewed.py export-ignore\n')
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_CONFIG_COUNT='1', GIT_CONFIG_KEY_0='color.ui', GIT_CONFIG_VALUE_0='never',
                   TAR_OPTIONS='--exclude=tests/tooling/test_reviewed.py',
                   REVIEWED_COMMIT=self.git('rev-parse', 'HEAD'))
        proc = subprocess.run(['bash', '-c', script], cwd=self.root, env=env,
                              text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('test_reviewed', proc.stderr)
        installed = Path(self.git('config', 'core.hooksPath'))
        self.assertTrue((installed / 'reference-transaction').is_file())

    def test_malformed_receipt_and_wrong_parent(self):
        self.record.write_text('null')
        self.git('update-ref', 'refs/heads/develop', self.head, allowed=False)
        self.approve()
        self.git('commit', '--allow-empty', '-m', 'test: unrelated', allowed=False)

    def test_shared_but_not_latest_roadmap_ancestor(self):
        self.git('switch', '-c', ROADMAP, self.head)
        self.git('commit', '--allow-empty', '-m', 'test: later')
        self.git('switch', 'develop')
        self.approve()
        self.git('update-ref', 'refs/heads/develop', self.head, allowed=False)