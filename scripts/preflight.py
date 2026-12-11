#!/usr/bin/env python3
"""Read-only local prerequisite diagnostic; no install, network, or secrets."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def version(cmd):
    # Use shell=False and a bounded timeout; .cmd launchers on Windows may require
    # an actual shell. Report this as unverified rather than invoking arbitrary shell.
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
        return r.returncode == 0, (r.stdout or r.stderr).strip().splitlines()[:1]
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, [type(exc).__name__]


def main():
    parser = argparse.ArgumentParser()
    default_agent = json.loads((Path(__file__).resolve().parents[1]/"starter.project.json").read_text(encoding="utf-8")).get("agent", "claude")
    parser.add_argument("--agent", choices=["codex","claude"], default=default_agent)
    args = parser.parse_args()
    ok = sys.version_info >= (3, 11)
    print(f"Python: {sys.version.split()[0]} ({'OK' if ok else 'REQUIRED >= 3.11'})")
    for tool, version_args in [('git',['--version']),('node',['--version']),('bun',['--version']),('uv',['--version']),(args.agent,['--version'])]:
        binary = shutil.which(tool)
        if binary:
            passed, info = version([binary,*version_args])
            print(f"{tool}: {' '.join(info)} ({'OK' if passed else 'UNVERIFIED'})")
        else:
            passed = False
            print(f"{tool}: MISSING")
        ok = ok and passed
    config = Path(os.environ.get('CLAUDE_CONFIG_DIR',str(Path.home()/'.claude')))
    if args.agent == 'claude':
        print('GStack canonical bin:', 'present' if (config/'skills/gstack/bin').is_dir() else 'not found (check configured path)')
    else:
        print('GStack Codex: inspect official setup status and actual skill catalogue; not verified by this script')
    binary = shutil.which('specify')
    if binary:
        passed, info = version([binary,'version'])
        print('Spec Kit:', ' '.join(info) if passed else 'UNVERIFIED')
    else:
        print('Spec Kit: not found (bootstrap required)')
    print('This diagnostic does not validate installed versions, provenance, runtime hooks, permissions, or remote CI.')
    return 0 if ok else 1

if __name__ == '__main__':
    raise SystemExit(main())
