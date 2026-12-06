import argparse
import json
import sys
from . import IMSC, inspect_bytes

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Check a static subset of TTML profile rules')
    parser.add_argument('--target', required=True, choices=(IMSC, 'ebu-tt-d-1.0.1'))
    parser.add_argument('--json', action='store_true')
    parser.add_argument('files', nargs='+')
    args = parser.parse_args(argv)
    results = []
    for filename in args.files:
        try:
            with open(filename, 'rb') as source:
                result = inspect_bytes(source.read(), filename, args.target)
        except OSError as exc:
            result = {'file': filename, 'status': 'fatal', 'fatal_error': str(exc), 'findings': []}
        results.append(result)
    findings = [f for r in results for f in r['findings']]
    summary = {'files': len(results), 'errors': sum(f['severity'] == 'error' for f in findings), 'warnings': sum(f['severity'] == 'warning' for f in findings), 'fatal': sum(r['status'] == 'fatal' for r in results)}
    if args.json:
        print(json.dumps({'target': args.target, 'files': results, 'summary': summary}, indent=2))
    else:
        for r in results:
            if r['fatal_error'] is not None: print('%s: fatal: %s' % (r['file'], r['fatal_error']), file=sys.stderr)
            for f in r['findings']: print('%s:%s %s %s: %s' % (f['file'], f['location'], f['check_id'], f['severity'], f['message']))
    return 2 if summary['fatal'] else 1 if summary['errors'] else 0

if __name__ == '__main__':
    sys.exit(main())
