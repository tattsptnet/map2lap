"""Advisory, offline check of the final collision mesh, before build cleanup."""
import json
import os
from pathlib import Path
import subprocess
import sys


def _write_report(path, report):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False), encoding='utf-8')
    os.replace(temporary, path)


def check(root, track, kn5, log=print, *, timeout=1800):
    """Never modify a driving surface. Preserve an explicit report even on failure."""
    root, kn5 = Path(root), Path(kn5)
    report_path = kn5.parent / 'data' / 'map2lap_quality.json'
    tools = root / 'tools'
    log('Road quality: checking exported collision geometry (route and network) ...')
    report = {'schema_version': 1, 'track': track, 'status': 'error', 'stages': []}
    try:
        # The Windows bundled interpreter uses a ._pth file. Explicitly add tools
        # rather than depending on its implicit script-directory search path.
        command = [sys.executable, '-B', '-c',
                   "import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); "
                   "runpy.run_module('validate_build',run_name='__main__')",
                   str(tools), track, '--build-root', str(root), '--kn5', str(kn5)]
        result = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=timeout,
                                env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        candidate = json.loads(result.stdout)
        if (result.returncode not in (0, 1) or candidate.get('track') != track
                or candidate.get('status') not in ('no_findings', 'review', 'partial')
                or not candidate.get('stages')):
            raise ValueError(f'Unexpected validation result (exit {result.returncode})')
        report = candidate
    except Exception as exc:
        # A validator error must not discard an otherwise successful build.
        report['error'] = f'{type(exc).__name__}: {exc}'
        log('Road quality: validation incomplete: ' + report['error'])
    try:
        _write_report(report_path, report)
        log(f'Road quality: {report["status"]}; report: {report_path}')
    except Exception as exc:
        log(f'Road quality: could not save report: {exc}')
        return 'error'
    return report['status']
