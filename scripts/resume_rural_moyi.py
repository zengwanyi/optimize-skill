"""Run the existing DeepSeek experiment with a local key and persistent status."""
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/rural-deepseek'


def now():
    return datetime.now(timezone.utc).isoformat()


def main():
    with (RUN / '.resume-moyi.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('This resume is already running') from None
        key = (ROOT / '.secrets/moyi.key').read_text().strip()
        if not key or not key.isascii():
            raise SystemExit('Local key file is empty or invalid')
        env = os.environ.copy()
        env['OPENAI_API_KEY'] = key
        state = {'pid': os.getpid(), 'started': now(), 'state': 'running',
                 'model': 'deepseek-flash', 'base_url': 'https://api.moyi-api.com/v1'}
        path = RUN / 'resume-moyi-status.json'
        def save():
            tmp = path.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + '\n')
            tmp.replace(path)
        save()
        try:
            result = subprocess.run([sys.executable, '-u', str(ROOT / 'scripts/train_rural.py'),
                                     '--config', 'data/rural/training_config_moyi.json'],
                                    cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                                    pass_fds=(lock.fileno(),))
            state.update(ended=now(), exit_code=result.returncode,
                         state='complete' if result.returncode == 0 else 'failed')
            save()
            raise SystemExit(result.returncode)
        except Exception as error:
            state.update(ended=now(), state='failed', error=str(error).replace(key, '[REDACTED]'))
            save()
            raise


if __name__ == '__main__':
    main()
