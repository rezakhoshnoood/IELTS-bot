"""Keep the simplified bot-only setup runnable and its documentation links intact."""
import re
from pathlib import Path

from ielts_daily.bot import COMMANDS

ROOT = Path(__file__).resolve().parents[1]


def test_retired_web_components_are_not_shipped():
    for relative in (
        'ielts_daily/workspace_api.py',
        'workspace/compose.yaml',
        'workspace/native.py',
        'workspace/templates/IELTS_Content_Studio.json',
        'workspace/templates/Telegram_Prompt_Automation_Standalone.json',
        '.devcontainer/devcontainer.json',
        'ielts-daily/bot_listener.py',
        'ielts-daily/config.example.json',
    ):
        assert not (ROOT / relative).exists(), relative


def test_bot_and_admin_entrypoints_remain_available():
    for relative in ('ielts_daily/__main__.py', 'ielts_daily/admin.py', 'ielts_daily/task_manager.py',
                     'ielts_daily/scheduler.py', 'ielts_daily/charts.py', 'compose.yaml'):
        assert (ROOT / relative).is_file(), relative
    assert {'admin', 'tasks', 'newtask', 'cancel', 'chat', 'sample', 'quiz'} <= {c for c, _ in COMMANDS}


def test_ci_only_installs_bot_runtime_and_validates_bot_compose():
    ci = (ROOT / '.github/workflows/tests.yml').read_text()
    assert 'docker compose config --quiet' in ci
    assert 'pytest -q' in ci and 'ruff check .' in ci
    assert 'workspace/' not in ci and 'n8n' not in ci and 'setup-node' not in ci


def test_root_documentation_has_no_broken_local_links():
    for relative in ('README.md', 'README_SETUP.md', 'TELEGRAM_ADMIN.md'):
        document = ROOT / relative
        for target in re.findall(r'\]\(([^)]+)\)', document.read_text()):
            if target.startswith(('https://', 'http://', '#')):
                continue
            path = target.split('#', 1)[0]
            assert (document.parent / path).is_file(), f'{relative}: {target}'
