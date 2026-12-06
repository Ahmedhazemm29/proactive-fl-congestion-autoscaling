<template>
  <!-- Analysis of one run folder: start it, follow its progress and look at its
       charts. Used on the ElasticScaling page (after a run) and on the Compare
       Runs page ("Charts" button). The backend draws the charts with the chart
       functions of analysis.py (Fastapitest.py, /api/scaler-eval/analysis/...). -->
  <div class="run-analysis">
    <div class="section-header">
      <h2>📈 Performance Analysis</h2>
      <div class="analysis-actions">
        <el-button
          v-if="showStartButton"
          type="warning"
          @click="start"
          :disabled="busy"
          :loading="busy"
        >
          <i class="el-icon-data-analysis"></i> Start Analysis
        </el-button>
        <el-button type="success" plain @click="viewResults">
          <i class="el-icon-view"></i> View Results
        </el-button>
        <el-button type="primary" plain @click="downloadAll">
          <i class="el-icon-download"></i> Download All
        </el-button>
      </div>
    </div>

    <el-row :gutter="20">
      <!-- Analysis Progress: status, current step and progress bar -->
      <el-col :span="12">
        <div class="analysis-card progress-card">
          <div class="analysis-card-header">
            <i class="el-icon-data-analysis"></i>
            <span>Analysis Progress</span>
          </div>
          <el-tag :type="statusTagType">{{ statusText }}</el-tag>
          <div class="analysis-step">{{ stepText }}</div>
          <el-progress
            :percentage="status.progress || 0"
            :status="progressStatus"
          ></el-progress>
          <div v-if="status.error" class="analysis-error">{{ status.error }}</div>
        </div>
      </el-col>

      <!-- Analysis Results: which run, how many charts -->
      <el-col :span="12">
        <div class="analysis-card results-card">
          <div class="analysis-card-header">
            <i class="el-icon-document"></i>
            <span>Analysis Results</span>
          </div>
          <div>Configuration: <b>{{ benchmark }} - {{ scaler }}</b></div>
          <div>Generated Charts: <b>{{ status.charts.length }}</b></div>
          <div class="run-folder">{{ runDir }}</div>
        </div>
      </el-col>
    </el-row>

    <!-- The charts, one tab each -->
    <div v-if="status.charts.length > 0" ref="chartsArea" class="charts-area">
      <div class="charts-title-row">
        <h3 class="charts-title">{{ benchmarkLabel || benchmark }} - {{ scalerLabel || scaler }} Analysis Charts</h3>
        <div class="charts-badges">
          <el-tag type="info" size="small">{{ shownCharts.length }} Charts</el-tag>
          <el-tag type="success" size="small">{{ benchmark }}</el-tag>
          <el-tag type="warning" size="small">{{ scaler }}</el-tag>
        </div>
      </div>

      <div class="chart-tabs">
        <el-button
          v-for="tab in tabs"
          :key="tab.file"
          :type="activeTab === tab.file ? 'primary' : ''"
          :disabled="!status.charts.includes(tab.file)"
          @click="activeTab = tab.file"
        >
          {{ tab.title }}
        </el-button>
      </div>

      <div class="chart-panel">
        <div class="chart-panel-header">
          <h4>{{ activeChart.title }}</h4>
          <div>
            <el-button size="small" type="primary" plain @click="downloadChart(activeChart.file)">
              <i class="el-icon-download"></i> Download
            </el-button>
            <el-button size="small" type="success" plain @click="fullScreen = true">
              <i class="el-icon-full-screen"></i> Full Screen
            </el-button>
            <el-button size="small" type="info" plain @click="refreshChart(activeChart.file)">
              <i class="el-icon-refresh"></i> Refresh
            </el-button>
          </div>
        </div>
        <img
          v-if="status.charts.includes(activeChart.file)"
          :src="chartUrl(activeChart.file)"
          :alt="activeChart.title"
          class="chart-image"
        >
        <el-empty v-else description="This chart has not been made yet" :image-size="80"></el-empty>
      </div>
    </div>

    <!-- Full Screen: the chart alone, as large as the window allows -->
    <el-dialog
      :visible.sync="fullScreen"
      :title="`${activeChart.title} - ${benchmark} - ${scaler}`"
      fullscreen
      append-to-body
    >
      <img :src="chartUrl(activeChart.file)" :alt="activeChart.title" class="chart-image-full">
    </el-dialog>
  </div>
</template>

<script>
// The charts shown as tabs: the file analysis.py writes and the tab title.
// The analysis makes more charts (P90, P95, P99, memory); Download All has them all.
const TABS = [
  { file: 'e2e-latency.png', title: 'End-to-End Latency' },
  { file: 'system-throughput.png', title: 'System Throughput' },
  { file: 'throughput-cpu.png', title: 'Throughput vs CPU' },
  { file: 'throughput-P50.png', title: 'Throughput vs P50 Latency' },
  { file: 'P50-cpu.png', title: 'P50 Latency vs CPU' },
  { file: 'cpu-mem-hot.png', title: 'CPU/Memory Heatmap' },
  { file: 'pods-vs-traffic.png', title: 'Pods vs Traffic' }
];

// Status before the backend has answered (same fields as the backend's status)
const IDLE = { status: 'idle', progress: 0, current_step: '', error: null, charts: [] };

export default {
  name: 'RunAnalysis',
  props: {
    // the run folder, e.g. tmp/online-boutique/dist1/wiki/KHPA-20/2026-12-05_21-03-55_x0.3
    runDir: { type: String, required: true },
    // benchmark and scaler of the run (ids, e.g. online-boutique, KHPA-20)
    benchmark: { type: String, default: '' },
    scaler: { type: String, default: '' },
    // display names for the title (e.g. Online Boutique, KHPA (20% CPU)); the ids if empty
    benchmarkLabel: { type: String, default: '' },
    scalerLabel: { type: String, default: '' },
    // false where the page has its own Start Analysis button
    showStartButton: { type: Boolean, default: true }
  },

  data() {
    return {
      tabs: TABS,
      status: { ...IDLE },
      activeTab: TABS[0].file,
      fullScreen: false,
      // numbers added to the chart URLs, so the browser loads a chart again:
      // version for all charts (new after an analysis), stamps per chart (Refresh)
      version: Date.now(),
      stamps: {},
      pollTimer: null
    };
  },

  computed: {
    // waiting or running: the status is polled until it is done or failed
    busy() {
      return ['waiting', 'running'].includes(this.status.status);
    },

    activeChart() {
      return TABS.find(tab => tab.file === this.activeTab) || TABS[0];
    },

    // the tab charts that exist
    shownCharts() {
      return TABS.filter(tab => this.status.charts.includes(tab.file));
    },

    statusTagType() {
      const types = { idle: 'info', waiting: 'info', running: 'warning', done: 'success', failed: 'danger' };
      return types[this.status.status] || 'info';
    },

    statusText() {
      const texts = { idle: 'Idle', waiting: 'Waiting', running: 'Running', done: 'Done', failed: 'Failed' };
      return texts[this.status.status] || this.status.status;
    },

    stepText() {
      if (this.status.current_step) {
        return this.status.current_step;
      }
      return this.status.status === 'idle' ? 'Not analysed yet' : '';
    },

    progressStatus() {
      if (this.status.status === 'done') return 'success';
      if (this.status.status === 'failed') return 'exception';
      return undefined;
    },

    // the backend's address (main.js, $http2)
    apiBase() {
      return this.$http2.defaults.baseURL;
    }
  },

  watch: {
    // a new run folder: start over with its status
    runDir: {
      immediate: true,
      handler() {
        this.stopPolling();
        this.status = { ...IDLE };
        this.activeTab = TABS[0].file;
        this.stamps = {};
        this.version = Date.now();
        this.fetchStatus();
      }
    }
  },

  beforeDestroy() {
    this.stopPolling();
  },

  methods: {
    // URL of one chart image (download = true: the browser saves it as a file)
    chartUrl(file, download = false) {
      const params = new URLSearchParams({
        run_dir: this.runDir,
        name: file,
        t: String(this.stamps[file] || this.version)
      });
      if (download) {
        params.set('download', 'true');
      }
      return `${this.apiBase}/api/scaler-eval/analysis/chart?${params.toString()}`;
    },

    async fetchStatus() {
      try {
        const response = await this.$http2.get('/api/scaler-eval/analysis/status', {
          params: { run_dir: this.runDir }
        });
        this.setStatus(response.data);
      } catch (error) {
        this.$message.error('Analysis status failed: ' + (error.response?.data?.detail || error.message));
      }
    },

    // New status from the backend: tell the page (event "status"), keep polling while busy
    setStatus(newStatus) {
      const wasBusy = this.busy;
      this.status = { ...IDLE, ...newStatus };
      this.$emit('status', this.status);
      if (wasBusy && this.status.status === 'done') {
        // new charts: load all images again
        this.version = Date.now();
        this.stamps = {};
        this.$message.success('Analysis completed');
      }
      if (wasBusy && this.status.status === 'failed') {
        this.$message.error('Analysis failed: ' + (this.status.error || ''));
      }
      if (this.busy) {
        this.stopPolling();
        this.pollTimer = setTimeout(() => this.fetchStatus(), 1500);
      }
    },

    stopPolling() {
      if (this.pollTimer) {
        clearTimeout(this.pollTimer);
        this.pollTimer = null;
      }
    },

    // Start Analysis: the backend draws all charts of the run in the background
    async start() {
      try {
        const response = await this.$http2.post('/api/scaler-eval/analysis/start', {
          run_dir: this.runDir
        });
        this.setStatus(response.data);
      } catch (error) {
        this.$message.error('Start Analysis failed: ' + (error.response?.data?.detail || error.message));
      }
    },

    // View Results: read the chart list again and scroll to the charts
    async viewResults() {
      await this.fetchStatus();
      if (this.status.charts.length === 0) {
        this.$message.info('No charts yet: press Start Analysis');
        return;
      }
      this.$nextTick(() => {
        if (this.$refs.chartsArea) {
          this.$refs.chartsArea.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    },

    // Download All: zip of the charts and the run's CSV and JSON files
    downloadAll() {
      const params = new URLSearchParams({ run_dir: this.runDir });
      this.download(`${this.apiBase}/api/scaler-eval/analysis/download-all?${params.toString()}`);
    },

    downloadChart(file) {
      this.download(this.chartUrl(file, true));
    },

    // Refresh: load the chart image again (and the chart list)
    refreshChart(file) {
      this.$set(this.stamps, file, Date.now());
      this.fetchStatus();
    },

    // The backend answers downloads as attachments, so following the link
    // saves the file and the page stays open
    download(url) {
      const link = document.createElement('a');
      link.href = url;
      link.style.display = 'none';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    }
  }
};
</script>

<style scoped>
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

.analysis-actions {
  display: flex;
  gap: 10px;
}

.analysis-actions .el-button + .el-button {
  margin-left: 0;
}

.analysis-card {
  background: linear-gradient(135deg, #ffffff 0%, #f8f9fa 100%);
  border: 2px solid #e9ecef;
  border-radius: 12px;
  padding: 20px;
  min-height: 170px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  text-align: center;
  color: #2c3e50;
}

.progress-card {
  border-left: 4px solid #409EFF;
}

.results-card {
  border-left: 4px solid #67C23A;
}

.analysis-card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 16px;
  font-weight: 600;
}

.analysis-card-header i {
  color: #E6A23C;
  font-size: 18px;
}

.analysis-card .el-progress {
  width: 100%;
}

.analysis-step {
  font-size: 13px;
  color: #606266;
}

.analysis-error {
  font-size: 12px;
  color: #F56C6C;
  word-break: break-word;
}

.run-folder {
  font-size: 12px;
  color: #909399;
  word-break: break-all;
}

.charts-area {
  margin-top: 30px;
}

.charts-title-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.charts-title {
  font-size: 18px;
  color: #2c3e50;
  margin: 0;
  padding-bottom: 8px;
  border-bottom: 3px solid #E6A23C;
}

.charts-badges {
  display: flex;
  gap: 8px;
}

.chart-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px;
  margin-bottom: 16px;
  background: #f5f7fa;
  border: 1px solid #ebeef5;
  border-radius: 8px;
}

.chart-tabs .el-button + .el-button {
  margin-left: 0;
}

.chart-panel {
  padding: 20px;
  background: #ffffff;
  border: 1px solid #ebeef5;
  border-radius: 8px;
}

.chart-panel-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 12px;
  margin-bottom: 16px;
  border-bottom: 1px solid #ebeef5;
}

.chart-panel-header h4 {
  font-size: 16px;
  color: #2c3e50;
  margin: 0;
}

.chart-image {
  display: block;
  max-width: 100%;
  margin: 0 auto;
}

.chart-image-full {
  display: block;
  max-width: 100%;
  max-height: calc(100vh - 120px);
  margin: 0 auto;
  object-fit: contain;
}
</style>
