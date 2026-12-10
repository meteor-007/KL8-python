/**
 * K8 page module: kl8_compress —— 选号辅助大区 · KL8 复式大底极限减码器
 */
(function () {
  if (!window.K8Pages || typeof window.K8Pages.register !== 'function') {
    console.error('[K8Pages] registry missing — load k8_pages.js first (kl8_compress)');
    return;
  }

  window.K8Pages.register(function (vueApi, ctx) {
    const { ref, computed, watch } = vueApi;
    const activeTab = ctx.activeTab;
    const openTab = typeof ctx.openTab === 'function' ? ctx.openTab : function () {};
    const addLog = typeof ctx.addLog === 'function' ? ctx.addLog : function () {};

    const TAB = 'kl8_compress_cockpit';
    const kl8cCatalog = ref(null);
    const kl8cCatalogError = ref('');
    const kl8cPoolText = ref('');
    const kl8cKeep = ref(8);
    const kl8cRule = ref('ensemble');
    const kl8cBacktestPeriods = ref(30);
    const kl8cResult = ref(null);
    const kl8cLoading = ref(false);
    const kl8cError = ref('');
    const kl8cShowAll = ref(false);
    const kl8cCopied = ref(false);
    const tprdPools = ref(null);
    const tprdPoolsError = ref('');
    const kl8cTprdLoading = ref(false);
    let catalogLoaded = false;
    let tprdLoaded = false;
    let autoRan = false;

    const pad2 = function (n) { return String(n).padStart(2, '0'); };
    const fmtBall = function (n) { return pad2(n); };
    const fmtNum = function (v, digits) {
      if (v === null || v === undefined || isNaN(Number(v))) return '—';
      return Number(v).toFixed(digits === undefined ? 3 : digits);
    };
    const fmtPct = function (v) {
      if (v === null || v === undefined || isNaN(Number(v))) return '—';
      return (Number(v) * 100).toFixed(1) + '%';
    };
    const fmtSignedPct = function (v) {
      if (v === null || v === undefined || isNaN(Number(v))) return '—';
      const x = Number(v) * 100;
      return (x >= 0 ? '+' : '') + x.toFixed(1) + '%';
    };

    const parsePool = function (text) {
      const parts = String(text || '').split(/[^0-9]+/).filter(Boolean);
      const nums = [];
      const seen = {};
      for (let i = 0; i < parts.length; i += 1) {
        const n = parseInt(parts[i], 10);
        if (!n || n < 1 || n > 80) continue;
        if (seen[n]) continue;
        seen[n] = true;
        nums.push(n);
      }
      return nums.sort(function (a, b) { return a - b; });
    };
    const poolToText = function (nums) {
      return (nums || []).map(pad2).join(' ');
    };

    const kl8cPool = computed(function () { return parsePool(kl8cPoolText.value); });
    const kl8cKillCount = computed(function () { return Math.max(kl8cPool.value.length - kl8cKeep.value, 0); });
    const kl8cCanRun = computed(function () {
      const n = kl8cPool.value.length;
      return n >= 2 && n <= 15 && kl8cKeep.value >= 1 && kl8cKeep.value < n;
    });
    const kl8cRules = computed(function () {
      return (kl8cCatalog.value && kl8cCatalog.value.rules) || [];
    });
    const kl8cNumberRows = computed(function () {
      const r = kl8cResult.value;
      if (!r) return [];
      const pool = r.pool || [];
      if (kl8cShowAll.value) {
        return (r.numbers || []).slice().sort(function (a, b) { return a.n - b.n; });
      }
      return (r.numbers || [])
        .filter(function (x) { return pool.indexOf(x.n) >= 0; })
        .sort(function (a, b) { return (a.kill_rank || 99) - (b.kill_rank || 99); });
    });
    const kl8cTprdChoices = computed(function () {
      const t = tprdPools.value;
      if (!t) return [];
      const out = [];
      const arr = [20, 25, 30];
      for (let i = 0; i < arr.length; i += 1) {
        if (Array.isArray(t['pool_' + arr[i]]) && t['pool_' + arr[i]].length) {
          out.push({ size: arr[i], label: 'pool_' + arr[i] });
        }
      }
      return out;
    });

    const tprdNums = function (arr) {
      if (!Array.isArray(arr)) return [];
      const out = [];
      for (let i = 0; i < arr.length; i += 1) {
        const item = arr[i];
        const n = typeof item === 'number' ? item : Number(item && (item.n || item.number || item.ball));
        if (n >= 1 && n <= 80) out.push(n);
      }
      return out;
    };

    const loadKl8cCatalog = async function () {
      if (catalogLoaded) return;
      try {
        const res = await fetch('/api/kl8-compress/catalog');
        const j = await res.json().catch(function () { return {}; });
        if (!res.ok) throw new Error(j.detail || ('HTTP ' + res.status));
        kl8cCatalog.value = j;
        catalogLoaded = true;
        if (j.defaults) {
          kl8cKeep.value = j.defaults.keep || 8;
          kl8cRule.value = j.defaults.rule || 'ensemble';
          kl8cBacktestPeriods.value = j.defaults.backtest_periods || 30;
        }
        if (!kl8cPoolText.value && j.latest_numbers && j.latest_numbers.length) {
          kl8cPoolText.value = poolToText(j.latest_numbers.slice(0, 15));
        }
        if (!autoRan) {
          autoRan = true;
          runKl8cCompress();
        }
      } catch (e) {
        kl8cCatalogError.value = '减码器初始化失败：' + e.message;
      }
    };

    const loadKl8cTprd = async function () {
      if (tprdLoaded) return;
      kl8cTprdLoading.value = true;
      try {
        const res = await fetch('/api/quant/tprd-v40/latest');
        const j = await res.json().catch(function () { return {}; });
        if (!res.ok) throw new Error(j.detail || ('HTTP ' + res.status));
        tprdPools.value = j.data || j;
        tprdLoaded = true;
      } catch (e) {
        tprdPoolsError.value = 'TPRD 数据不可用：' + e.message;
      } finally {
        kl8cTprdLoading.value = false;
      }
    };

    const runKl8cCompress = async function () {
      if (!kl8cCanRun.value) {
        kl8cError.value = '大底需 2~15 码，且保留码数必须小于大底码数';
        return;
      }
      kl8cLoading.value = true;
      kl8cError.value = '';
      try {
        const payload = {
          pool: kl8cPool.value,
          keep: kl8cKeep.value,
          rule: kl8cRule.value,
          backtest_periods: kl8cBacktestPeriods.value
        };
        const res = await fetch('/api/kl8-compress/compress', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const j = await res.json().catch(function () { return {}; });
        if (!res.ok) throw new Error(j.detail || ('HTTP ' + res.status));
        kl8cResult.value = j;
        kl8cShowAll.value = false;
        addLog('✂️ 减码完成：保留 ' + j.kept.length + ' 码 / 杀出 ' + j.killed.length + ' 码（' + j.rule_label + '）', 'success');
      } catch (e) {
        kl8cError.value = '减码失败：' + e.message;
        addLog('❌ 减码失败：' + e.message, 'error');
      } finally {
        kl8cLoading.value = false;
      }
    };

    const rerunIfNeeded = function () {
      if (kl8cResult.value && kl8cCanRun.value) runKl8cCompress();
    };
    const setKl8cKeep = function (k) {
      if (kl8cKeep.value === k) return;
      kl8cKeep.value = k;
      rerunIfNeeded();
    };
    const setKl8cBacktest = function (p) {
      if (kl8cBacktestPeriods.value === p) return;
      kl8cBacktestPeriods.value = p;
      rerunIfNeeded();
    };
    const setKl8cRule = function (key) {
      if (kl8cRule.value === key) return;
      kl8cRule.value = key;
      rerunIfNeeded();
    };

    const applyKl8cDraw = function (kind) {
      const c = kl8cCatalog.value;
      if (!c) return;
      if (kind === 'latest15') {
        kl8cPoolText.value = poolToText((c.latest_numbers || []).slice(0, 15));
        addLog('已填入上期排序前 15 码', 'info');
      } else if (kind === 'union3') {
        const seen = {};
        const nums = [];
        (c.recent_draws || []).slice(0, 3).forEach(function (d) {
          (d.numbers || []).forEach(function (n) { if (!seen[n]) { seen[n] = true; nums.push(n); } });
        });
        nums.sort(function (a, b) { return a - b; });
        kl8cPoolText.value = poolToText(nums.slice(0, 15));
        addLog('已填入近 3 期并集' + (nums.length > 15 ? '（截取前 15 码）' : ''), 'info');
      }
      rerunIfNeeded();
    };
    const clearKl8cPool = function () {
      kl8cPoolText.value = '';
      kl8cResult.value = null;
      kl8cError.value = '';
    };

    const applyKl8cTprdPool = function (size) {
      const t = tprdPools.value;
      if (!t) {
        tprdPoolsError.value = 'TPRD 数据未就绪，先打开 TPRD 驾驶舱拉取一次';
        return;
      }
      let arr = t['pool_' + size] || t.pool_20 || [];
      const nums = tprdNums(arr).slice(0, 15);
      if (!nums.length) {
        tprdPoolsError.value = 'TPRD 池为空，无法导入';
        return;
      }
      kl8cPoolText.value = poolToText(nums);
      tprdPoolsError.value = '';
      addLog('已从 TPRD 导入 ' + nums.length + ' 码大底', 'info');
      rerunIfNeeded();
    };

    const copyRaw = async function (text) {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(text);
          return true;
        }
      } catch (e) { /* fall through */ }
      try {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        return ok;
      } catch (e) {
        return false;
      }
    };

    const buildKl8cText = function () {
      const r = kl8cResult.value;
      if (!r) return '';
      const lines = [];
      lines.push('KL8 复式大底极限减码 | 目标期 ' + (r.period || '--'));
      lines.push('大底(' + r.pool_size + '): ' + r.pool.map(pad2).join(' '));
      lines.push('规则: ' + r.rule_label + ' | 保留(' + r.keep + '): ' + r.kept.map(pad2).join(' '));
      lines.push('杀出(' + r.kill_count + '): ' + r.killed.map(pad2).join(' '));
      lines.push('回测 ' + r.backtest.periods + ' 期命中率 ' + fmtPct(r.backtest.hit_rate)
        + '（Wilson ' + fmtPct(r.backtest.wilson_low) + '~' + fmtPct(r.backtest.wilson_high)
        + '，随机 ' + fmtPct(r.backtest.random_hit_rate) + '）');
      return lines.join('\n');
    };

    const copyKl8cResult = async function () {
      const text = buildKl8cText();
      if (!text) return;
      const ok = await copyRaw(text);
      if (ok) {
        kl8cCopied.value = true;
        setTimeout(function () { kl8cCopied.value = false; }, 1800);
        addLog('已复制减码结果', 'success');
      } else {
        addLog('复制失败：浏览器阻止了剪贴板', 'warn');
      }
    };

    const openKl8cInTprd = function () {
      const r = kl8cResult.value;
      if (!r) return;
      try {
        window.__kl8cHandoff = {
          pool: r.pool.slice(),
          kept: r.kept.slice(),
          killed: r.killed.slice(),
          period: r.period,
          rule_label: r.rule_label,
          at: Date.now()
        };
      } catch (e) { /* ignore */ }
      addLog('已把保留 ' + r.kept.length + ' 码交给 TPRD 缩水器', 'info');
      openTab('tprd_v40_cockpit');
    };
    const openKl8cTprdPage = function () { openTab('tprd_v40_cockpit'); };

    watch(activeTab, function (tab) {
      if (tab === TAB) {
        loadKl8cCatalog();
        loadKl8cTprd();
      }
    });
    if (activeTab && activeTab.value === TAB) {
      loadKl8cCatalog();
      loadKl8cTprd();
    }

    return {
      kl8cCatalog,
      kl8cCatalogError,
      kl8cPoolText,
      kl8cKeep,
      kl8cRule,
      kl8cBacktestPeriods,
      kl8cResult,
      kl8cLoading,
      kl8cError,
      kl8cShowAll,
      kl8cCopied,
      tprdPools,
      tprdPoolsError,
      kl8cTprdLoading,
      kl8cPool,
      kl8cKillCount,
      kl8cCanRun,
      kl8cRules,
      kl8cNumberRows,
      kl8cTprdChoices,
      fmtBall,
      fmtNum,
      fmtPct,
      fmtSignedPct,
      loadKl8cCatalog,
      loadKl8cTprd,
      runKl8cCompress,
      setKl8cKeep,
      setKl8cBacktest,
      setKl8cRule,
      applyKl8cDraw,
      clearKl8cPool,
      applyKl8cTprdPool,
      copyKl8cResult,
      openKl8cInTprd,
      openKl8cTprdPage
    };
  });
})();