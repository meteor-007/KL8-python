/**
 * K8 page module: consensus_straddle (三维交集共识定胆与选2冷热对冲)
 * Registered via K8Pages; merged into Vue setup() bindings.
 * 数据源：GET /api/consensus_straddle/summary（引擎落盘快照，与研报第 1.2 节同口径）
 */
(function () {
  if (!window.K8Pages || typeof window.K8Pages.register !== 'function') {
    console.error('[K8Pages] registry missing — load k8_pages.js first (consensus)');
    return;
  }

  window.K8Pages.register(function (vueApi, ctx) {
    const { ref } = vueApi;
    const { openTab, addLog, isRunning, startLogPolling, terminalLogs } = ctx;

    const consensusSummary = ref(null);
    const consensusLoading = ref(false);
    const consensusError = ref('');
    // Trinity 子模块留档（只读）：Trinity Top12 / 传统AI / mRMR / 方案2
    const trinityBundle = ref(null);
    const trinityBundleLoading = ref(false);
    const fetchTrinityBundle = async () => {
      trinityBundleLoading.value = true;
      try {
        const res = await fetch('/api/quant/trinity-bundle');
        trinityBundle.value = res.ok ? await res.json() : null;
      } catch (err) {
        console.error('获取 Trinity 子模块留档失败:', err);
      } finally {
        trinityBundleLoading.value = false;
      }
    };

    const fetchConsensusSummary = async () => {
      fetchTrinityBundle();
      consensusLoading.value = true;
      consensusError.value = '';
      try {
        const res = await fetch('/api/consensus_straddle/summary');
        if (res.ok) {
          consensusSummary.value = await res.json();
        } else if (res.status === 404) {
          consensusSummary.value = null;
          consensusError.value = '暂无当期快照，点击「立即重算」或先跑全流程。';
        } else {
          consensusError.value = '接口返回 ' + res.status;
        }
      } catch (err) {
        consensusError.value = '拉取失败: ' + err.message;
      } finally {
        consensusLoading.value = false;
      }
    };

    const triggerConsensusRun = async () => {
      if (isRunning.value) return;
      try {
        isRunning.value = true;
        openTab('live_terminal');
        terminalLogs.value = [];
        addLog('🚀 三维共识推演任务已提交后台...', 'info');
        const res = await fetch('/api/pipeline/run-consensus-straddle', { method: 'POST' });
        if (res.ok) {
          const data = await res.json();
          startLogPolling(data.task_id, async () => {
            await fetchConsensusSummary();
            addLog('✨ 三维共识快照已刷新', 'success');
          });
        } else {
          addLog('❌ 启动三维共识任务失败: HTTP ' + res.status, 'danger');
          isRunning.value = false;
        }
      } catch (err) {
        isRunning.value = false;
        addLog('❌ 启动三维共识任务失败: ' + err.message, 'danger');
      }
    };

    return {
      consensusSummary,
      consensusLoading,
      consensusError,
      trinityBundle,
      trinityBundleLoading,
      fetchTrinityBundle,
      fetchConsensusSummary,
      triggerConsensusRun,
    };
  });
})();
