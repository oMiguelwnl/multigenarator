"""Guard the protected-branch commit policy against unsafe PR triggers."""

import unittest
from pathlib import Path


WORKFLOW = Path(__file__).resolve().parents[2] / '.github/workflows/conventional-commits.yml'


class CommitWorkflowTests(unittest.TestCase):
    def test_pr_trigger_runs_without_elevated_target_event(self):
        workflow = WORKFLOW.read_text(encoding='utf-8')
        self.assertIn('  pull_request:\n    branches: [main, develop]', workflow)
        self.assertNotIn('pull_request_target:', workflow)
        self.assertIn('ref: ${{ github.event.pull_request.base.sha || github.sha }}', workflow)
        self.assertIn('persist-credentials: false', workflow)
        self.assertIn('HEAD_SHA: ${{ github.event.pull_request.head.sha || github.sha }}', workflow)
        self.assertIn('git fetch --no-tags origin "$HEAD_SHA"', workflow)
        self.assertIn('python3 scripts/check_commit_range.py', workflow)

    def test_existing_nonconforming_merge_commit_is_grandfathered(self):
        workflow = WORKFLOW.read_text(encoding='utf-8')
        self.assertIn(
            '--grandfather 37ded875d073209595d3f7604e38a32a780d11c8',
            workflow,
        )


if __name__ == '__main__':
    unittest.main()