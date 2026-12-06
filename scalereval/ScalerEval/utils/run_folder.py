"""
One folder per run.

Every evaluation run writes its files into its own folder:

    tmp/{benchmark}/dist{load_dist}/{exp}/{scaler}/{run_id}/

run_id is the start date and time (UTC, the same clock as the timestamps in
record.csv) plus the load size, for example 2026-12-06_14-05-30_x0.5.
The folder is made once, when the run starts, and an existing folder is never
reused (if the name is taken, _2, _3, ... is added).

Next to the results, run_info.json says what the run was: benchmark, scaler,
load size, start and end time, status (running, finished, failed), the git
commit of the code and, once the run has finished, its 4 scores.

All code that builds a path to a result folder under tmp/ uses this file.
"""
import json
import os
import subprocess
from datetime import datetime, timezone

# All results live under tmp/ (in the backend container: /app/tmp, which
# build_run.sh mounts from the laptop, so results survive the container).
TMP_DIR = 'tmp'

# The file in every run folder that says what the run was
RUN_INFO_FILE = 'run_info.json'

# Subfolder of a run folder for the chart images (they can always be made again)
CHARTS_DIR = 'charts'


# ---------- Run id and folder ----------

def format_load_scale(load_scale) -> str:
    """0.3 -> '0.3', 0.5 -> '0.5' (no trailing zeros)."""
    return f'{float(load_scale):g}'


def make_run_id(start: datetime, load_scale) -> str:
    """Start date and time plus load size, e.g. 2026-12-06_14-05-30_x0.5"""
    return f"{start.strftime('%Y-%m-%d_%H-%M-%S')}_x{format_load_scale(load_scale)}"


def run_folder(benchmark, load_dist, exp_name, scaler, run_id) -> str:
    """Path of one run's folder: tmp/{benchmark}/dist{load_dist}/{exp}/{scaler}/{run_id}"""
    return os.path.join(TMP_DIR, benchmark, f'dist{load_dist}', exp_name, scaler, run_id)


def charts_folder(run_dir: str) -> str:
    """Where the charts of a run go: {run_dir}/charts"""
    return os.path.join(run_dir, CHARTS_DIR)


def load_scale_of(config) -> float:
    """
    The load size (scale factor of the Wikipedia trace) a run uses:
    the chosen one (config.locust_load_scale), else the benchmark's default,
    which is the first entry of its 'load_sizes' in config/exp_config.py.
    """
    if config.locust_load_scale is not None:
        return float(config.locust_load_scale)
    load_sizes = config.benchmarks[config.select_benchmark]['load_sizes']
    return float(list(load_sizes)[0])


def create_run_folder(config, start: datetime):
    """
    Make the folder of a new run and return (run_id, run_dir).
    Never reuses a folder: if it already exists, _2, _3, ... is added.
    """
    base_run_id = make_run_id(start, load_scale_of(config))
    run_id = base_run_id
    number = 1
    while True:
        run_dir = run_folder(config.select_benchmark, config.locust_load_dist,
                             config.locust_exp_name, config.select_scaler, run_id)
        try:
            os.makedirs(run_dir)  # raises FileExistsError if the folder exists
            return run_id, run_dir
        except FileExistsError:
            number += 1
            run_id = f'{base_run_id}_{number}'


def find_run_folders(base: str = TMP_DIR, skip: tuple = ()) -> list:
    """
    All run folders under base, sorted: folders that hold a record.csv and a
    _stats.csv. Folders named in skip (paths) and charts/ folders are skipped.
    """
    skip = {os.path.normpath(path) for path in skip}
    runs = []
    for folder, subfolders, files in os.walk(base):
        # do not walk into charts/ or skipped folders; walk in sorted order
        subfolders[:] = sorted(
            name for name in subfolders
            if name != CHARTS_DIR and os.path.normpath(os.path.join(folder, name)) not in skip
        )
        if 'record.csv' in files and '_stats.csv' in files:
            runs.append(folder)
    return runs


def resolve_run_dir(run_dir: str) -> str:
    """
    Check a run folder named by the UI, e.g.
    tmp/online-boutique/dist1/wiki/None/2026-12-03_21-41-36_x0.3, and return
    it in the same form (tmp/...). Only folders inside tmp/ that hold a
    record.csv are accepted, so a request cannot reach other files ('..').
    Raises ValueError otherwise.
    """
    tmp = os.path.realpath(TMP_DIR)
    full = os.path.realpath(run_dir or '')
    if full == tmp or os.path.commonpath([tmp, full]) != tmp:
        raise ValueError(f'Not a folder inside {TMP_DIR}/: {run_dir}')
    if not os.path.isfile(os.path.join(full, 'record.csv')):
        raise ValueError(f'Not a run folder (no record.csv): {run_dir}')
    return os.path.join(TMP_DIR, os.path.relpath(full, tmp))


# ---------- run_info.json ----------

def read_run_info(run_dir: str):
    """The run_info.json of a run folder as a dict, or None if there is none."""
    path = os.path.join(run_dir, RUN_INFO_FILE)
    if not os.path.isfile(path):
        return None
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def write_run_info(run_dir: str, info: dict):
    """Write run_info.json (first to a temporary file, so a reader never sees half a file)."""
    path = os.path.join(run_dir, RUN_INFO_FILE)
    tmp_path = path + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(info, f, indent=2)
        f.write('\n')
    os.replace(tmp_path, path)


def git_commit() -> str:
    """
    Git commit of the code that runs. build_run.sh passes it to the backend
    container as SCALEREVAL_GIT_COMMIT (the container has no .git folder);
    outside the container git is asked directly.
    """
    commit = os.environ.get('SCALEREVAL_GIT_COMMIT')
    if commit:
        return commit
    try:
        result = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True,
                                text=True, timeout=5, check=True)
        return result.stdout.strip()
    except Exception:
        return 'unknown'


def now_utc() -> datetime:
    """Current time in UTC, without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0)


def new_run(config):
    """
    Start a run: make its folder and a run_info.json with status "running".
    Returns (run_id, run_dir). Call this once, when the run starts.
    """
    start = now_utc()
    run_id, run_dir = create_run_folder(config, start)
    write_run_info(run_dir, {
        'run_id': run_id,
        'benchmark': config.select_benchmark,
        'scaler': config.select_scaler,
        'load_scale_factor': load_scale_of(config),
        'load_dist': config.locust_load_dist,
        'exp': config.locust_exp_name,
        'duration_s': config.locust_exp_time,
        'start_time': start.isoformat(),
        'end_time': None,
        'status': 'running',
        'git_commit': git_commit(),
        'scores': None,
    })
    return run_id, run_dir


def finish_run(run_dir: str, scores: dict):
    """Mark a run as finished and save its 4 scores in run_info.json."""
    info = read_run_info(run_dir) or {}
    info['end_time'] = now_utc().isoformat()
    info['status'] = 'finished'
    info['scores'] = scores
    write_run_info(run_dir, info)


def fail_run(run_dir: str, error: str):
    """Mark a run as failed in run_info.json, with the error text."""
    info = read_run_info(run_dir) or {}
    info['end_time'] = now_utc().isoformat()
    info['status'] = 'failed'
    info['error'] = error
    write_run_info(run_dir, info)
