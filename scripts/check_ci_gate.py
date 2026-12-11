#!/usr/bin/env python3
"""Require successful results for all configured CI jobs; fail closed."""
import argparse
import json
import os
import sys


def verify(required, needs):
    if not required or len(set(required)) != len(required):
        return ['Required job list must be nonempty and unique']
    if not isinstance(needs, dict):
        return ['needs must be a JSON object']
    errors = []
    for name in required:
        job = needs.get(name)
        result = job.get('result') if isinstance(job, dict) else None
        if result != 'success':
            errors.append(f'{name}: expected success, got {result!r}')
    # Additional needs are also actual dependencies of the gate; no silent skip.
    for name in sorted(set(needs)-set(required)):
        errors.append(f'{name}: unexpected job in needs; review required list')
    return errors


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--required', nargs='+', required=True)
    parser.add_argument('--input', help='JSON file; otherwise NEEDS_JSON environment variable')
    args=parser.parse_args()
    try:
        if args.input:
            with open(args.input,encoding='utf-8') as file:
                needs=json.load(file)
        else:
            needs=json.loads(os.environ.get('NEEDS_JSON',''))
    except (OSError,ValueError) as exc:
        print(f'Invalid needs data: {exc}',file=sys.stderr)
        return 1
    errors=verify(args.required,needs)
    if errors:
        print('\n'.join(errors),file=sys.stderr)
        return 1
    print('All required CI jobs reported success.')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
