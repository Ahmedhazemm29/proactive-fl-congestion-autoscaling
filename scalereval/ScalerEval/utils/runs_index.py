"""
The runs for the Compare Runs page.

One row per run folder under tmp/ that holds a record.csv and a _stats.csv:
what the run was (date, benchmark, scaler, load size, peak users, status)
and its 4 scores from the unchanged formulas in eval.py (score_run).

Reference rows: the authors' runs in tmp/result.zip. The zip is only read:
it is unpacked once into tmp/authors_extracted/ and its runs are scored the
same way. The authors' folder 'hipster' is Online Boutique (online-boutique
in this repo). Their load size is not written down anywhere, so it is
inferred from the peak user count (see load_scale_from_peak).
"""
import os
import threading
import zipfile
from functools import lru_cache

import numpy as np
import pandas as pd

from config.exp_config import Config
from eval import score_run
from utils.run_folder import TMP_DIR, find_run_folders, read_run_info

AUTHORS_ZIP = os.path.join(TMP_DIR, 'result.zip')
AUTHORS_DIR = os.path.join(TMP_DIR, 'authors_extracted')
# written after a complete unpack, so an interrupted one is done again
AUTHORS_DONE = os.path.join(AUTHORS_DIR, '.extracted')
# the authors' benchmark folder names -> the names in this repo
AUTHORS_BENCHMARKS = {'hipster': 'online-boutique', 'sockshop': 'sockshop'}

_lock = threading.Lock()  # one listing at a time (unpacking, cache)
_cache = {}               # run folder -> (stamps of its files, row)


# ---------- The authors' runs ----------

def extract_authors_runs():
    """Unpack tmp/result.zip into tmp/authors_extracted/ once. The zip is only read."""
    if os.path.isfile(AUTHORS_DONE) or not os.path.isfile(AUTHORS_ZIP):
        return
    with zipfile.ZipFile(AUTHORS_ZIP) as archive:
        for member in archive.infolist():
            # only plain relative paths: no absolute path, no '..'
            if member.filename.startswith('/') or '..' in member.filename.split('/'):
                continue
            archive.extract(member, AUTHORS_DIR)
    with open(AUTHORS_DONE, 'w', encoding='utf-8') as f:
        f.write('Unpacked from tmp/result.zip for the Compare Runs page.\n')


# ---------- Load size and peak users ----------

@lru_cache(maxsize=None)
def planned_peak_users(benchmark: str, load_scale: float, exp: str = 'wiki') -> int:
    """
    The highest user count Locust is told to reach for a load size, computed
    the way load/{benchmark}/{exp}_locustfile.py builds its stages: the trace
    load/{benchmark}/{exp}.csv is cut into 20 windows (one per minute) and a
    window's users = int(mean of the window x scale factor).
    """
    trace = pd.read_csv(os.path.join('load', benchmark, f'{exp}.csv'))['count'].tolist()
    window_num = 20
    segm_len = int(len(trace) / window_num)
    return max(int(np.mean(trace[i * segm_len:(i + 1) * segm_len]) * load_scale)
               for i in range(window_num))


def load_scale_from_peak(config: Config, benchmark: str, peak_users):
    """The benchmark's load size whose planned peak is the run's peak user count, or None."""
    if peak_users is None:
        return None
    load_sizes = config.benchmarks.get(benchmark, {}).get('load_sizes', {})
    for scale in load_sizes:
        if planned_peak_users(benchmark, float(scale)) == peak_users:
            return float(scale)
    return None


def peak_users_of(run_dir: str):
    """Highest 'User Count' in the run's _stats_history.csv (Locust), or None."""
    path = os.path.join(run_dir, '_stats_history.csv')
    if not os.path.isfile(path):
        return None
    users = pd.read_csv(path, usecols=['User Count'])['User Count']
    return int(users.max()) if len(users) else None


# ---------- One row per run ----------

def _utc_text(value):
    """A time as 'YYYY-MM-DD HH:MM:SS' in UTC, or None."""
    if not value:
        return None
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is not None:
        stamp = stamp.tz_convert('UTC')
    return stamp.strftime('%Y-%m-%d %H:%M:%S')


def _first_record_time(run_dir: str):
    """First timestamp in record.csv (UTC), or None."""
    path = os.path.join(run_dir, 'record.csv')
    try:
        first = pd.read_csv(path, usecols=['timestamp'], nrows=1)['timestamp']
        return _utc_text(first.iloc[0]) if len(first) else None
    except (ValueError, OSError):
        return None


def _make_row(config: Config, run_dir: str, source: str) -> dict:
    """What a run was and its 4 scores. source: 'own' or 'authors'."""
    info = read_run_info(run_dir) or {}
    # own runs:      tmp/{benchmark}/dist{n}/{exp}/{scaler}/{run_id}
    # authors' runs: tmp/authors_extracted/{benchmark}/dist{n}/{exp}/{scaler}
    base = AUTHORS_DIR if source == 'authors' else TMP_DIR
    parts = os.path.relpath(run_dir, base).split(os.sep)
    folder_benchmark = parts[0]
    benchmark = info.get('benchmark') or AUTHORS_BENCHMARKS.get(folder_benchmark, folder_benchmark)
    scaler = info.get('scaler') or (parts[3] if len(parts) > 3 else '')

    peak_users = peak_users_of(run_dir)
    if info.get('load_scale_factor') is not None:
        load_scale, load_scale_source = float(info['load_scale_factor']), 'run_info.json'
    else:
        load_scale = load_scale_from_peak(config, benchmark, peak_users)
        load_scale_source = 'peak users' if load_scale is not None else None

    # the 4 scores, from the unchanged formulas in eval.py
    scores, error = None, None
    try:
        sla = config.benchmarks.get(benchmark, {}).get('SLA')
        if sla is None:
            raise ValueError(f'no SLA for benchmark {benchmark} in config/exp_config.py')
        scores = score_run(run_dir, sla)
    except Exception as e:
        error = f'{type(e).__name__}: {e}'

    return {
        'run_dir': run_dir,
        'source': source,
        'run_id': info.get('run_id') or os.path.basename(run_dir),
        'date': _utc_text(info.get('start_time')) or _first_record_time(run_dir),
        'benchmark': benchmark,
        'folder_benchmark': folder_benchmark,
        'scaler': scaler,
        'load_scale': load_scale,
        'load_scale_source': load_scale_source,
        'peak_users': peak_users,
        'status': "authors' run" if source == 'authors' else info.get('status', 'unknown'),
        'note': info.get('note'),
        'scores': scores,
        'error': error,
    }


def _stamps(run_dir: str):
    """Size and change time of the files a row is made from (to know when to make it again)."""
    stamps = []
    for name in ('record.csv', '_stats.csv', '_stats_history.csv', 'run_info.json'):
        try:
            stat = os.stat(os.path.join(run_dir, name))
            stamps.append((name, stat.st_size, stat.st_mtime_ns))
        except OSError:
            stamps.append((name, None, None))
    return tuple(stamps)


def list_runs() -> list:
    """
    All rows: the runs in tmp/ (sorted by folder), then the authors' runs.
    A row is computed again only when one of its files changed.
    """
    with _lock:
        extract_authors_runs()
        config = Config()
        rows = []
        folders = [(run_dir, 'own') for run_dir in find_run_folders(TMP_DIR, skip=(AUTHORS_DIR,))]
        if os.path.isdir(AUTHORS_DIR):
            folders += [(run_dir, 'authors') for run_dir in find_run_folders(AUTHORS_DIR)]
        for run_dir, source in folders:
            stamps = _stamps(run_dir)
            cached = _cache.get(run_dir)
            if cached is None or cached[0] != stamps:
                cached = (stamps, _make_row(config, run_dir, source))
                _cache[run_dir] = cached
            rows.append(dict(cached[1]))
        return rows
