"""Isolated Linux deployment regression checks; never touches production services."""
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent

class DeployTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='llm-deploy-test-')
        self.root = Path(self.tmp.name)
        self.src = self.root / 'source'
        self.app = self.root / 'app'
        self.fixture(self.src)

    def tearDown(self):
        self.tmp.cleanup()

    def fixture(self, root):
        for name in ['backend', 'frontend/dist', 'deploy']:
            (root / name).mkdir(parents=True, exist_ok=True)
        for name in ['deploy.sh', 'llm-backend.service', 'nginx-llm-manager.conf']:
            shutil.copy2(HERE / name, root / 'deploy' / name)
        (root / 'backend/.env.example').write_text('SECRET_KEY=placeholder\n')
        (root / 'frontend/dist/index.html').write_text('fixture frontend')
        (root / 'backend/code.py').write_text('version1')

    def run_deploy(self, *args, ok=True, **options):
        env = {**os.environ, 'APP_DIR': str(self.app),
               'RUN_USER': pwd.getpwuid(os.getuid()).pw_name,
               'RUN_GROUP': __import__('grp').getgrgid(os.getgid()).gr_name,
               'SYSTEMD_DIR': str(self.root / 'systemd'),
               'NGINX_AVAILABLE': str(self.root / 'available'),
               'NGINX_ENABLED': str(self.root / 'enabled'),
               'STAGE_ROOT': str(self.root / 'stage'), **options}
        result = subprocess.run(['bash', str(self.src / 'deploy/deploy.sh'),
                                 '--skip-apt', '--skip-venv', '--skip-frontend', *args],
                                env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result

    def test_fresh_and_repeat_preserve_data_and_settings(self):
        self.src.chmod(0o700)
        (self.src / 'frontend/dist').chmod(0o700)
        (self.src / 'frontend/dist/index.html').chmod(0o600)
        self.run_deploy(DOMAIN='example.test', BACKEND_PORT='9123')
        self.assertTrue((self.app / 'frontend/dist/index.html').stat().st_mode & 0o004)
        self.assertTrue(self.app.stat().st_mode & 0o001)
        env = (self.app / 'backend/.env').read_bytes()
        self.assertNotIn(b'placeholder', env)
        with sqlite3.connect(self.app / 'backend/llm_platform.db') as db:
            db.execute('create table sentinel (id integer)')
        for name in ['uploads/user.txt', 'models/model.txt']:
            p = self.app / 'backend' / name
            p.parent.mkdir(exist_ok=True)
            p.write_text('must survive')
        (self.src / 'backend/code.py').write_text('version2')
        self.run_deploy('--update')
        self.assertEqual((self.app / 'backend/.env').read_bytes(), env)
        self.assertEqual((self.app / 'backend/code.py').read_text(), 'version2')
        self.assertEqual((self.app / 'backend/uploads/user.txt').read_text(), 'must survive')
        nginx = (self.root / 'available/llm-manager').read_text()
        self.assertIn('server_name example.test;', nginx)
        self.assertIn('location /docs', nginx)
        self.assertIn('location = /openapi.json', nginx)
        self.assertIn('--bind 127.0.0.1:9123', (self.root / 'systemd/llm-backend.service').read_text())
        self.assertEqual((self.app / 'frontend/dist/index.html').read_text(), 'fixture frontend')

    def test_nested_source_and_runtime_survive(self):
        self.src = self.app / 'LLM-manager-main'
        self.fixture(self.src)
        (self.src / 'backend/.env').write_text('SECRET_KEY=keep-source-secret\n')
        with sqlite3.connect(self.src / 'backend/llm_platform.db') as db:
            db.execute('create table sentinel (id integer)')
            db.execute('insert into sentinel values (7)')
        self.run_deploy()
        self.assertTrue((self.src / 'backend/.env').exists())
        self.assertEqual((self.app / 'backend/.env').read_text(), 'SECRET_KEY=keep-source-secret\n')
        with sqlite3.connect(self.app / 'backend/llm_platform.db') as db:
            self.assertEqual(db.execute('select id from sentinel').fetchone(), (7,))

    def test_update_fetches_saved_source_and_refuses_dirty_tree(self):
        def git(*args):
            return subprocess.check_output(['git', *map(str, args)], stderr=subprocess.STDOUT, text=True)
        (self.src / 'deploy/deploy.sh').write_text('#!/bin/bash\ncat "$(dirname "$0")/../backend/code.py"\n')
        git('init', '-b', 'main', self.src)
        git('-C', self.src, 'config', 'user.email', 'test@example.invalid')
        git('-C', self.src, 'config', 'user.name', 'Test')
        git('-C', self.src, 'add', '.')
        git('-C', self.src, 'commit', '-m', 'initial')
        remote = self.root / 'remote.git'
        git('clone', '--bare', self.src, remote)
        git('-C', self.src, 'remote', 'add', 'origin', remote)
        git('-C', self.src, 'fetch', 'origin')
        git('-C', self.src, 'branch', '--set-upstream-to=origin/main', 'main')
        writer = self.root / 'writer'
        git('clone', remote, writer)
        (writer / 'backend/code.py').write_text('fetched-version')
        git('-C', writer, 'add', 'backend/code.py')
        git('-C', writer, '-c', 'user.email=test@example.invalid', '-c', 'user.name=Test', 'commit', '-m', 'update')
        git('-C', writer, 'push')
        (self.app / 'deploy').mkdir(parents=True)
        shutil.copy2(HERE / 'update.sh', self.app / 'deploy/update.sh')
        (self.app / 'deploy-settings.json').write_text(json.dumps({'SOURCE_DIR': str(self.src)}))
        result = subprocess.run(['bash', str(self.app / 'deploy/update.sh')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('fetched-version', result.stdout)
        (self.src / 'backend/code.py').write_text('local-edit')
        result = subprocess.run(['bash', str(self.app / 'deploy/update.sh')], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.src / 'backend/code.py').read_text(), 'local-edit')

    def test_missing_dist_fails(self):
        shutil.rmtree(self.src / 'frontend/dist')
        self.run_deploy(ok=False)

    def test_custom_nginx_is_preserved(self):
        (self.root / 'available').mkdir()
        site = self.root / 'available/llm-manager'
        site.write_text('# custom TLS configuration\n')
        self.run_deploy()
        self.assertEqual(site.read_text(), '# custom TLS configuration\n')
        self.assertTrue(site.with_suffix('.candidate').exists())

    def test_destination_inside_source_rejected(self):
        self.app = self.src / 'nested'
        self.run_deploy(ok=False)

if __name__ == '__main__':
    unittest.main(verbosity=2)
