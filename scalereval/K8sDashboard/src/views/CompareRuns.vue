<template>
  <!-- Compare Runs: one row per run folder (with record.csv and _stats.csv) and
       its 4 scores from the unchanged formulas in eval.py, next to the authors'
       runs from tmp/result.zip. The backend makes the list
       (Fastapitest.py /api/scaler-eval/runs, utils/runs_index.py). -->
  <div class="compare-runs-page">
    <el-card class="page-card">
      <div class="page-header">
        <h1>📊 Compare Runs</h1>
        <p>Every run with its scores, next to the authors' runs from tmp/result.zip</p>
      </div>

      <!-- Runs table -->
      <el-card class="section-card">
        <div class="section-header">
          <h2>🗂️ Runs</h2>
          <div class="section-actions">
            <el-button plain @click="loadRuns" :loading="loading">
              <i class="el-icon-refresh"></i> Refresh
            </el-button>
            <el-button type="success" plain @click="exportCsv" :disabled="sortedRuns.length === 0">
              <i class="el-icon-download"></i> Export CSV
            </el-button>
          </div>
        </div>

        <!-- Filters: one row above everything they scope (table, charts, CSV) -->
        <div class="filters">
          <el-select v-model="filters.benchmarks" multiple clearable collapse-tags placeholder="All benchmarks">
            <el-option v-for="name in benchmarkOptions" :key="name" :label="name" :value="name"></el-option>
          </el-select>
          <el-select v-model="filters.scalers" multiple clearable collapse-tags placeholder="All scalers">
            <el-option v-for="name in scalerOptions" :key="name" :label="name" :value="name"></el-option>
          </el-select>
          <el-select v-model="filters.loadScales" multiple clearable collapse-tags placeholder="All load sizes">
            <el-option v-for="scale in loadScaleOptions" :key="scale" :label="formatLoadScale(scale)" :value="scale"></el-option>
          </el-select>
          <span class="filter-count">{{ sortedRuns.length }} of {{ runs.length }} runs shown, {{ pickedRuns.length }} picked</span>
        </div>

        <el-table
          ref="table"
          :data="sortedRuns"
          row-key="run_dir"
          border
          stripe
          v-loading="loading"
          :default-sort="{ prop: sort.prop, order: sort.order }"
          @sort-change="onSortChange"
          @selection-change="onSelectionChange"
        >
          <el-table-column type="selection" width="45" :reserve-selection="true"></el-table-column>
          <el-table-column prop="date" label="Date (UTC)" sortable="custom" width="180"></el-table-column>
          <el-table-column prop="benchmark" label="Benchmark" sortable="custom" min-width="140">
            <template slot-scope="{ row }">
              {{ row.benchmark }}
              <div v-if="row.folder_benchmark !== row.benchmark" class="cell-note">folder: {{ row.folder_benchmark }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="scaler" label="Scaler" sortable="custom" width="110"></el-table-column>
          <el-table-column prop="load_scale" label="Load size" sortable="custom" width="105">
            <template slot-scope="{ row }">
              {{ formatLoadScale(row.load_scale) }}
              <el-tooltip
                v-if="row.load_scale_source === 'peak users'"
                content="Not recorded for this run: inferred from its peak user count"
                placement="top"
              >
                <i class="el-icon-info cell-hint"></i>
              </el-tooltip>
            </template>
          </el-table-column>
          <el-table-column prop="peak_users" label="Peak users" sortable="custom" width="110" align="right"></el-table-column>
          <el-table-column prop="status" label="Status" sortable="custom" min-width="150">
            <template slot-scope="{ row }">
              <el-tag :type="statusTagType(row.status)" size="small">{{ row.status }}</el-tag>
              <div v-if="row.note" class="cell-note">{{ row.note }}</div>
              <div v-if="row.error" class="cell-error">{{ row.error }}</div>
            </template>
          </el-table-column>
          <el-table-column
            v-for="score in scores"
            :key="score.key"
            :prop="score.key"
            :label="score.title"
            sortable="custom"
            align="right"
            min-width="125"
          >
            <template slot-scope="{ row }">{{ formatScore(score, row[score.key]) }}</template>
          </el-table-column>
          <el-table-column label="Analysis" width="105" align="center">
            <template slot-scope="{ row }">
              <el-button size="mini" type="warning" plain @click="openCharts(row)">
                <i class="el-icon-picture-outline"></i> Charts
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <p class="table-hint">
          Scores: eval.py, unchanged. SLA violation rate: share of the traffic at the entry
          gateway in seconds whose P90 latency was above the SLA. Success rate: 1 - failures /
          requests (Locust). CPU score and Memory score: sums of namespace_vCPU and
          namespace_memory over the run; their units are not verified.
        </p>
      </el-card>

      <!-- One bar chart per score for the picked runs -->
      <el-card class="section-card">
        <div class="section-header">
          <h2>📈 Scores of the picked runs</h2>
        </div>
        <el-empty
          v-if="pickedRuns.length === 0"
          description="Pick runs with the checkboxes in the table to compare their scores"
          :image-size="80"
        ></el-empty>
        <div v-else>
          <!-- Legend: which color is which kind of run (shown when both kinds are picked) -->
          <div v-if="pickedSources.length > 1" class="chart-legend">
            <span v-for="source in pickedSources" :key="source" class="legend-item">
              <span class="legend-swatch" :style="{ background: SOURCE_COLORS[source] }"></span>
              {{ SOURCE_NAMES[source] }}
            </span>
          </div>
          <el-row :gutter="20">
            <el-col v-for="score in scores" :key="score.key" :span="12">
              <div class="score-chart-card">
                <h3>{{ score.title }}</h3>
                <p class="score-chart-sub">{{ score.subtitle }}</p>
                <div :ref="`chart_${score.key}`" class="score-chart" :style="{ height: chartHeight + 'px' }"></div>
              </div>
            </el-col>
          </el-row>
        </div>
      </el-card>
    </el-card>

    <!-- Charts of one run: the Performance Analysis section of the ElasticScaling page -->
    <el-dialog
      :visible.sync="chartsDialog.visible"
      :title="chartsDialogTitle"
      width="90%"
      top="4vh"
      append-to-body
      @closed="chartsDialog.run = null"
    >
      <run-analysis
        v-if="chartsDialog.run"
        :run-dir="chartsDialog.run.run_dir"
        :benchmark="chartsDialog.run.benchmark"
        :scaler="chartsDialog.run.scaler"
      ></run-analysis>
    </el-dialog>
  </div>
</template>

<script>
import * as echarts from 'echarts';
import RunAnalysis from '@/components/RunAnalysis.vue';

// The 4 scores (keys as the backend sends them)
const SCORES = [
  { key: 'sla_violation_rate', title: 'SLA violation rate', percent: true,
    subtitle: 'Share of gateway traffic above the SLA (P90). Lower is better.' },
  { key: 'success_rate', title: 'Success rate', percent: true,
    subtitle: 'Share of Locust requests that succeeded. Higher is better.' },
  { key: 'cpu_score', title: 'CPU score', decimals: 1,
    subtitle: 'Sum of namespace_vCPU over the run (unit not verified).' },
  { key: 'memory_score', title: 'Memory score', decimals: 0,
    subtitle: 'Sum of namespace_memory over the run (unit not verified).' }
];

// Bar colors: categorical slots 1 and 2 of the chart palette (checked for
// color-blind separation); text stays in the text colors below
const SOURCE_COLORS = { own: '#257de0', authors: '#f47230' };
const SOURCE_NAMES = { own: 'Your runs', authors: "Authors' runs" };
const TEXT_PRIMARY = '#191919';
const TEXT_SECONDARY = '#666666';
const GRIDLINE = '#e7e7e7';
const AXIS_LINE = '#c2c2c2';

const NO_SCORES = { sla_violation_rate: null, success_rate: null, cpu_score: null, memory_score: null };

// Text from the data goes into the chart tooltip as text, never as HTML
function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, ch => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// One CSV cell: quoted when needed; text starting with = + - @ is prefixed with '
// so a spreadsheet does not run it as a formula
function csvCell(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'number') return String(value);
  let text = String(value);
  if (/^[=+\-@]/.test(text)) text = `'${text}`;
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export default {
  name: 'CompareRuns',
  components: { RunAnalysis },

  data() {
    return {
      scores: SCORES,
      SOURCE_COLORS,
      SOURCE_NAMES,
      runs: [],
      loading: false,
      filters: { benchmarks: [], scalers: [], loadScales: [] },
      sort: { prop: 'date', order: 'descending' },
      pickedDirs: [],  // run folders ticked in the table
      chartsDialog: { visible: false, run: null }
    };
  },

  computed: {
    benchmarkOptions() {
      return [...new Set(this.runs.map(run => run.benchmark))].sort();
    },
    scalerOptions() {
      return [...new Set(this.runs.map(run => run.scaler))].sort();
    },
    loadScaleOptions() {
      return [...new Set(this.runs.map(run => run.load_scale).filter(scale => scale !== null))].sort((a, b) => a - b);
    },

    // the runs the filters let through (an empty filter lets everything through)
    filteredRuns() {
      const { benchmarks, scalers, loadScales } = this.filters;
      return this.runs.filter(run =>
        (benchmarks.length === 0 || benchmarks.includes(run.benchmark)) &&
        (scalers.length === 0 || scalers.includes(run.scaler)) &&
        (loadScales.length === 0 || loadScales.includes(run.load_scale))
      );
    },

    // filtered runs in the table's sort order (empty values last)
    sortedRuns() {
      const { prop, order } = this.sort;
      const runs = [...this.filteredRuns];
      if (!prop || !order) return runs;
      const direction = order === 'ascending' ? 1 : -1;
      return runs.sort((a, b) => {
        const x = a[prop];
        const y = b[prop];
        if (x === null || x === undefined) return (y === null || y === undefined) ? 0 : 1;
        if (y === null || y === undefined) return -1;
        if (typeof x === 'number' && typeof y === 'number') return (x - y) * direction;
        return String(x).localeCompare(String(y)) * direction;
      });
    },

    // the ticked runs that the filters show, in table order (the charts' order)
    pickedRuns() {
      const picked = new Set(this.pickedDirs);
      return this.sortedRuns.filter(run => picked.has(run.run_dir));
    },

    pickedSources() {
      return ['own', 'authors'].filter(source => this.pickedRuns.some(run => run.source === source));
    },

    // several benchmarks among the picked runs: their chart labels name the benchmark
    pickedBenchmarkCount() {
      return new Set(this.pickedRuns.map(run => run.benchmark)).size;
    },

    // room for every bar (24px) plus the axis below
    chartHeight() {
      return Math.max(160, 60 + 34 * this.pickedRuns.length);
    },

    // an authors' run has no run id of its own (its folder is the scaler's folder)
    chartsDialogTitle() {
      const run = this.chartsDialog.run;
      if (!run) return '';
      const what = `${run.benchmark}, ${run.scaler}, load ${this.formatLoadScale(run.load_scale)}`;
      return run.source === 'authors' ? `Charts: ${what} (authors' run)` : `Charts: ${what}, run ${run.run_id}`;
    }
  },

  watch: {
    // the charts follow the picked runs, the filters and the sort order
    pickedRuns() {
      this.renderCharts();
    }
  },

  created() {
    this.charts = {};  // echarts instances, one per score (not reactive)
    this.onResize = () => Object.values(this.charts).forEach(chart => chart.resize());
  },

  mounted() {
    window.addEventListener('resize', this.onResize);
    this.loadRuns();
  },

  beforeDestroy() {
    window.removeEventListener('resize', this.onResize);
    this.disposeCharts();
  },

  methods: {
    async loadRuns() {
      this.loading = true;
      try {
        const response = await this.$http2.get('/api/scaler-eval/runs');
        // the 4 scores become columns of the row
        this.runs = (response.data.runs || []).map(run => ({ ...run, ...NO_SCORES, ...(run.scores || {}) }));
      } catch (error) {
        this.$message.error('Loading the runs failed: ' + (error.response?.data?.detail || error.message));
      } finally {
        this.loading = false;
      }
    },

    onSortChange({ prop, order }) {
      this.sort = { prop, order };
    },

    onSelectionChange(selection) {
      this.pickedDirs = selection.map(run => run.run_dir);
    },

    openCharts(run) {
      this.chartsDialog = { visible: true, run };
    },

    // ---------- Formatting ----------

    formatLoadScale(scale) {
      return scale === null || scale === undefined ? '?' : `×${Number(scale)}`;
    },

    formatScore(score, value) {
      if (value === null || value === undefined) return '—';
      if (score.percent) return `${(value * 100).toFixed(2)}%`;
      return value.toLocaleString('en-US', {
        minimumFractionDigits: score.decimals,
        maximumFractionDigits: score.decimals
      });
    },

    statusTagType(status) {
      const types = { finished: 'success', running: 'warning', failed: 'danger' };
      return types[status] || 'info';
    },

    // name of a run on the charts' axis
    runLabel(run) {
      const where = run.source === 'authors' ? 'authors' : (run.date || '').slice(5, 16);
      const label = `${run.scaler} ${this.formatLoadScale(run.load_scale)} · ${where}`;
      return this.pickedBenchmarkCount > 1 ? `${run.benchmark} · ${label}` : label;
    },

    // ---------- Charts ----------

    renderCharts() {
      this.$nextTick(() => {
        if (this.pickedRuns.length === 0) {
          this.disposeCharts();
          return;
        }
        SCORES.forEach(score => {
          const ref = this.$refs[`chart_${score.key}`];
          const box = Array.isArray(ref) ? ref[0] : ref;
          if (!box) return;
          let chart = this.charts[score.key];
          if (chart && chart.getDom() !== box) {
            chart.dispose();
            chart = null;
          }
          if (!chart) {
            chart = echarts.init(box);
            this.charts[score.key] = chart;
          }
          chart.setOption(this.chartOption(score, this.pickedRuns), true);
          chart.resize();
        });
      });
    },

    disposeCharts() {
      Object.values(this.charts).forEach(chart => chart.dispose());
      this.charts = {};
    },

    // one horizontal bar per picked run (same order in all 4 charts);
    // two series, one per kind of run, drawn in the same slot
    chartOption(score, runs) {
      const valueOf = run => {
        const value = run[score.key];
        if (value === null || value === undefined) return '-';
        return score.percent ? value * 100 : value;
      };
      const format = value => this.formatScore(score, score.percent ? value / 100 : value);
      const series = source => ({
        name: SOURCE_NAMES[source],
        type: 'bar',
        data: runs.map(run => (run.source === source ? valueOf(run) : '-')),
        barMaxWidth: 24,
        barGap: '-100%',
        itemStyle: { color: SOURCE_COLORS[source], borderRadius: [0, 4, 4, 0] },
        label: {
          show: true,
          position: 'right',
          color: TEXT_PRIMARY,
          fontSize: 11,
          formatter: params => format(params.value)
        },
        emphasis: { itemStyle: { opacity: 0.8 } }
      });
      return {
        animation: false,
        grid: { left: 8, right: 70, top: 8, bottom: 8, containLabel: true },
        tooltip: {
          trigger: 'item',
          formatter: params => `<b>${escapeHtml(format(params.value))}</b><br>${escapeHtml(params.name)}`
        },
        xAxis: {
          type: 'value',
          axisLine: { show: true, lineStyle: { color: AXIS_LINE } },
          splitLine: { lineStyle: { color: GRIDLINE, width: 1, type: 'solid' } },
          axisLabel: {
            color: TEXT_SECONDARY,
            formatter: value => {
              if (score.percent) return `${value}%`;
              return Math.abs(value) >= 10000 ? `${value / 1000}K` : value.toLocaleString('en-US');
            }
          }
        },
        yAxis: {
          type: 'category',
          inverse: true,
          data: runs.map(run => this.runLabel(run)),
          axisLine: { lineStyle: { color: AXIS_LINE } },
          axisTick: { show: false },
          axisLabel: { color: TEXT_SECONDARY, fontSize: 11 }
        },
        series: ['own', 'authors'].map(series)
      };
    },

    // ---------- CSV ----------

    // Export CSV: the rows shown (filters and sort order), all values unrounded
    exportCsv() {
      const columns = [
        ['date_utc', run => run.date],
        ['source', run => run.source],
        ['benchmark', run => run.benchmark],
        ['folder_benchmark', run => run.folder_benchmark],
        ['scaler', run => run.scaler],
        ['load_scale', run => run.load_scale],
        ['load_scale_source', run => run.load_scale_source],
        ['peak_users', run => run.peak_users],
        ['status', run => run.status],
        ['note', run => run.note],
        ['sla_violation_rate', run => run.sla_violation_rate],
        ['success_rate', run => run.success_rate],
        ['cpu_score', run => run.cpu_score],
        ['memory_score', run => run.memory_score],
        ['run_id', run => run.run_id],
        ['run_dir', run => run.run_dir],
        ['error', run => run.error]
      ];
      const lines = [columns.map(([name]) => name).join(',')];
      this.sortedRuns.forEach(run => {
        lines.push(columns.map(([, get]) => csvCell(get(run))).join(','));
      });
      const blob = new Blob([lines.join('\n') + '\n'], { type: 'text/csv' });
      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `scalereval-runs-${new Date().toISOString().slice(0, 19).replace(/:/g, '-')}.csv`;
      link.style.display = 'none';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    }
  }
};
</script>

<style scoped>
.compare-runs-page {
  padding: 0px 20px 20px 20px;
  background-color: #f5f7fa;
  min-height: 100vh;
}

.page-card {
  max-width: 1600px;
  margin: 0 auto;
  border-radius: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
}

.page-header {
  text-align: center;
  padding: 20px 0 30px;
  border-bottom: 1px solid #ebeef5;
  margin-bottom: 30px;
}

.page-header h1 {
  font-size: 28px;
  color: #2c3e50;
  margin-bottom: 10px;
}

.page-header p {
  color: #7f8c8d;
  font-size: 16px;
}

.section-card {
  max-width: 1400px;
  margin: 0 auto 30px;
  border-radius: 8px;
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 20px;
  padding-bottom: 15px;
  border-bottom: 1px solid #ebeef5;
}

.section-header h2 {
  font-size: 20px;
  color: #2c3e50;
  margin: 0;
}

.section-actions {
  display: flex;
  gap: 10px;
}

.section-actions .el-button + .el-button {
  margin-left: 0;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 16px;
}

.filters .el-select {
  width: 220px;
}

.filter-count {
  color: #909399;
  font-size: 13px;
}

.cell-note {
  font-size: 12px;
  color: #909399;
  /* wrap between words (the table's cells break anywhere, even inside a word) */
  word-break: break-word;
}

.cell-error {
  font-size: 12px;
  color: #F56C6C;
  word-break: break-word;
}

.cell-hint {
  color: #909399;
  margin-left: 4px;
  cursor: help;
}

.table-hint {
  font-size: 12px;
  color: #909399;
  margin: 12px 0 0;
  line-height: 1.5;
}

.chart-legend {
  display: flex;
  gap: 20px;
  margin-bottom: 12px;
  font-size: 13px;
  color: #666666;
}

.legend-item {
  display: flex;
  align-items: center;
  gap: 6px;
}

.legend-swatch {
  width: 12px;
  height: 12px;
  border-radius: 2px;
}

.score-chart-card {
  padding: 16px;
  margin-bottom: 20px;
  background: #ffffff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
}

.score-chart-card h3 {
  font-size: 16px;
  color: #191919;
  margin: 0 0 4px;
}

.score-chart-sub {
  font-size: 12px;
  color: #666666;
  margin: 0 0 8px;
}

.score-chart {
  width: 100%;
}
</style>
