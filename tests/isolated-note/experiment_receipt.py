"""Foreground supervisor for the fixed synthetic experiment only. No live jobs."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

SCRIPT = Path(__file__).with_name('long_experiment.py')
TIMEOUT = 650  # synthesis limits 120 + 60 + 60, job 285, startup and cleanup


def save(directory, fields):
    temp = directory/'pending'
    with temp.open('x') as out:
        json.dump(fields, out, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, directory/'status.json')


def summary(output, mock):
    if len(output) > 4096:
        raise ValueError
    data = json.loads(output)
    if data['mock'] is not mock or data['seconds'] != 1200:
        raise ValueError
    fields = 'bytes seconds preparation_s job_s decode_ms cpu_s maxrss_bytes'
    if not mock:
        fields += ' reference_words words edits wer model_ms recognition_ms'
    metrics = {key:data[key] for key in fields.split()}
    if not all(type(x) in (int, float) and math.isfinite(x) and x >= 0 for x in metrics.values()):
        raise ValueError
    if not mock:
        anchors = data['anchors']
        if type(anchors) is not list or len(anchors)!=3 or any(type(x) is not bool for x in anchors):
            raise ValueError
        metrics['anchors'] = anchors
    return metrics


def supervise(directory, command, mock, timeout=TIMEOUT):
    os.umask(0o077)
    directory.mkdir(mode=0o700)  # never overwrite or rerun an existing attempt
    start = monotonic()
    record = dict(state='starting', mock=mock)
    save(directory, record)
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, close_fds=True) as proc:
        record.update(state='running', pid=proc.pid)
        save(directory, record)
        try:
            output, _ = proc.communicate(timeout=timeout)
            record.update(state='unverified')
            try:
                metrics = summary(output, mock)
            except (ValueError, TypeError, KeyError, OverflowError):
                pass
            else:
                record['metrics'] = metrics
                if proc.returncode == 0 and all(metrics.get('anchors', [])):
                    record['state'] = 'mock_complete' if mock else 'completed'
                elif not mock and not all(metrics['anchors']):
                    record['state'] = 'anchor_miss'
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            record.update(state='timeout_cleanup_unverified')
        record.update(exit_code=proc.returncode, elapsed_s=round(monotonic()-start, 3))
        save(directory, record)
    return 0 if record['state'] in ('mock_complete','completed') else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('directory', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--mock', action='store_true')
    mode.add_argument('--sealed', type=Path)
    args = parser.parse_args()
    cmd = [sys.executable, '-I', '-B', str(SCRIPT)]
    if args.sealed:
        if not sys.flags.isolated or not sys.flags.dont_write_bytecode:
            raise ValueError('require isolated supervisor')
        cmd += ['--sealed', str(args.sealed)]
    else:
        cmd.append('--mock')
    raise SystemExit(supervise(args.directory, cmd, args.mock))
