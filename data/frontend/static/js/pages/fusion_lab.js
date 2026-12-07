/**
 * K8 page module: fusion_lab —— 今日全维度选号实验室
 * 后端: GET /api/fusion-lab/overview  (只读，缺产物时后端现算)
 */
(function () {
  if (!window.K8Pages || typeof window.K8Pages.register !== 'function') {
    console.error('[K8Pages] registry missing — load k8_pages.js first (fusion_lab)');
    return;
  }

  window.K8Pages.register(function (vueApi) {
    const { ref } = vueApi;

    const fusionLabData = ref(null);
    const fusionLabLoading = ref(false);
    const fusionLabError = ref('');
    const fusionLabTab = ref('quality');
    const fusionLabTabs = [
      { k: 'quality', label: '组合打分' },
      { k: 'fusion', label: '融合选号' },
      { k: 'dims', label: '胆码/杀号/回测' },
      { k: 'pattern', label: '形态研究', },
    ];

    const loadFusionLab = async (force) => {
      if (fusionLabLoading.value) return;
      if (!force && fusionLabData.value) return;
      fusionLabLoading.value = true;
      fusionLabError.value = '';
      try {
        const r = await fetch('/api/fusion-lab/overview');
        const j = await r.json();
        if (!r.ok) throw new Error((j && j.detail) || ('HTTP ' + r.status));
        if (j && j.status && j.status !== 'ok') throw new Error(j.message || '后端返回异常');
        fusionLabData.value = j;
      } catch (e) {
        fusionLabError.value = e && e.message ? e.message : String(e);
      } finally {
        fusionLabLoading.value = false;
      }
    };

    return {
      fusionLabData,
      fusionLabLoading,
      fusionLabError,
      fusionLabTab,
      fusionLabTabs,
      loadFusionLab,
    };
  });
})();