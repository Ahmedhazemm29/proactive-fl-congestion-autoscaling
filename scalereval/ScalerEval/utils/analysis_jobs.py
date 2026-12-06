"""
Analysis of one run: draws the charts of analysis.py for a run folder.

The analysis runs in a background thread, so the backend keeps answering
while it draws. matplotlib uses its Agg backend: it only writes PNG files
(the backend has no screen). Only one analysis draws at a time, because
matplotlib's pyplot is not thread-safe; a second one waits ("waiting").

The charts go into the run folder's charts/ subfolder. charts/analysis.json
keeps the outcome (done or failed, with the error text), so a finished
analysis is still known after the backend restarts.

Status of an analysis: idle (never analysed), waiting, running, done, failed.
"""
import io
import json
import os
import re
import threading
import traceback
import zipfile

from utils.run_folder import TMP_DIR, charts_folder, now_utc

# outcome of the last analysis of a run, kept in its charts/ folder
ANALYSIS_FILE = 'analysis.json'

# a chart's file name: letters, digits, '_', '-' and '.', ending in .png (no folders)
CHART_NAME = re.compile(r'[A-Za-z0-9_.-]+\.png')

_jobs = {}                         # run folder -> status of its analysis (since the backend started)
_jobs_lock = threading.Lock()      # guards _jobs
_one_at_a_time = threading.Lock()  # held while an analysis draws


def _chart_steps(analysis, save_dir, record, locust_stats):
    """
    The chart functions of analysis.py (unchanged), in the order its __main__
    calls them, each as (text for the UI, function that draws).
    """
    return [
        ('End-to-end latency', lambda: analysis.e2e_latency_analysis(save_dir, record)),
        ('System throughput', lambda: analysis.system_throughput_analysis(save_dir, record, locust_stats)),
        ('Throughput vs CPU and memory', lambda: analysis.pod_throughput_metric_analysis(save_dir, record)),
        ('Throughput vs latency', lambda: analysis.pod_throughput_latency_analysis(save_dir, record)),
        ('Latency vs CPU and memory', lambda: analysis.latency_metric_analysis(save_dir, record)),
        ('CPU/memory heatmap', lambda: analysis.cpu_mem_hot(save_dir, record)),
        ('Pods vs traffic', lambda: analysis.pods_vs_traffic(save_dir, record)),
    ]


# ---------- Charts of a run folder ----------

def list_charts(run_dir: str) -> list:
    """Names of the chart images of a run folder, sorted."""
    folder = charts_folder(run_dir)
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if CHART_NAME.fullmatch(name))


def chart_path(run_dir: str, name: str) -> str:
    """Path of one chart image. ValueError for a bad name, FileNotFoundError if it is missing."""
    if not CHART_NAME.fullmatch(name or ''):
        raise ValueError(f'Not a chart name: {name}')
    path = os.path.join(charts_folder(run_dir), name)
    if not os.path.isfile(path):
        raise FileNotFoundError(f'No chart {name} in {run_dir}')
    return path


def zip_run(run_dir: str):
    """
    Download All: a zip with the run's charts (charts/*.png) and its CSV and
    JSON files. Returns (zip content, file name). The file name comes from
    the folder, e.g. online-boutique_dist1_wiki_None_2026-12-03_21-41-36_x0.3.zip
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        for name in sorted(os.listdir(run_dir)):
            path = os.path.join(run_dir, name)
            if os.path.isfile(path) and name.endswith(('.csv', '.json')):
                zip_file.write(path, name)
        for name in list_charts(run_dir):
            zip_file.write(os.path.join(charts_folder(run_dir), name), f'charts/{name}')
    parts = os.path.relpath(run_dir, TMP_DIR).split(os.sep)
    return buffer.getvalue(), '_'.join(parts) + '.zip'


# ---------- Status ----------

def _new_status(status: str, step: str) -> dict:
    return {'status': status, 'progress': 0, 'current_step': step, 'error': None,
            'started_at': None, 'finished_at': None}


def _saved_outcome(run_dir: str):
    """The run's charts/analysis.json as a dict, or None."""
    path = os.path.join(charts_folder(run_dir), ANALYSIS_FILE)
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def analysis_status(run_dir: str) -> dict:
    """
    Status of the analysis of a run folder: status (idle, waiting, running,
    done, failed), progress (0-100), current_step, error, start and end
    time, and the chart images that exist.
    """
    with _jobs_lock:
        job = dict(_jobs[run_dir]) if run_dir in _jobs else None
    if job is None:
        # not analysed since the backend started: the saved outcome, if any
        job = _saved_outcome(run_dir) or _new_status('idle', '')
    job['run_dir'] = run_dir
    job['charts'] = list_charts(run_dir)
    return job


def _update(run_dir: str, **changes):
    with _jobs_lock:
        _jobs[run_dir].update(changes)


# ---------- Running an analysis ----------

def start_analysis(run_dir: str) -> dict:
    """
    Start the analysis of a run folder in a background thread and return its
    status. If it is already waiting or running, nothing new is started.
    """
    with _jobs_lock:
        job = _jobs.get(run_dir)
        if job is None or job['status'] not in ('waiting', 'running'):
            _jobs[run_dir] = _new_status('waiting', 'Waiting to start')
            threading.Thread(target=_analyse, args=(run_dir,), daemon=True).start()
    return analysis_status(run_dir)


def _analyse(run_dir: str):
    """Draw all charts of a run folder (runs in its own thread)."""
    with _one_at_a_time:
        _update(run_dir, status='running', progress=0, started_at=now_utc().isoformat(),
                current_step='Loading record.csv and _stats_history.csv')
        plt = None
        try:
            import matplotlib
            matplotlib.use('Agg')  # draw into PNG files only, no window
            import matplotlib.pyplot as plt
            import analysis

            save_dir = charts_folder(run_dir)
            os.makedirs(save_dir, exist_ok=True)
            record, locust_stats = analysis.load_data(run_dir)
            steps = _chart_steps(analysis, save_dir, record, locust_stats)
            total = len(steps) + 1  # loading the data counts as one step
            for number, (text, draw) in enumerate(steps, start=1):
                _update(run_dir, progress=round(100 * number / total),
                        current_step=f'Drawing: {text} ({number}/{len(steps)})')
                draw()
            _finish(run_dir, 'done', 'Analysis completed', None)
        except Exception as e:
            traceback.print_exc()
            _finish(run_dir, 'failed', 'Analysis failed', f'{type(e).__name__}: {e}')
        finally:
            if plt is not None:
                plt.close('all')  # a chart that failed may leave a figure open


def _finish(run_dir: str, status: str, step: str, error):
    """End of an analysis: its final status, also saved in charts/analysis.json."""
    changes = {'status': status, 'current_step': step, 'error': error,
               'finished_at': now_utc().isoformat()}
    if status == 'done':
        changes['progress'] = 100
    _update(run_dir, **changes)
    with _jobs_lock:
        outcome = dict(_jobs[run_dir])
    try:
        folder = charts_folder(run_dir)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, ANALYSIS_FILE)
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            json.dump(outcome, f, indent=2)
            f.write('\n')
        os.replace(path + '.tmp', path)
    except OSError:
        traceback.print_exc()
