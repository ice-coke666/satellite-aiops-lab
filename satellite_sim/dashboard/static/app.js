// ── WebSocket connection ────────────────────────────────────────────────────
let ws = null;
let isPaused = false;
const MAX_POINTS = 120;

function connectWS() {
  const url = `ws://${location.host}/ws`;
  ws = new WebSocket(url);
  ws.onopen = () => {
    document.getElementById('conn-dot').className = 'dot connected';
    addCmdLog('info', '已连接到仿真服务器');
    loadFaultCatalog();
  };
  ws.onclose = () => {
    document.getElementById('conn-dot').className = 'dot disconnected';
    setTimeout(connectWS, 3000);
  };
  ws.onerror = () => { ws.close(); };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    handleMessage(msg);
  };
}

function handleMessage(msg) {
  if (msg.type === 'telemetry') updateDashboard(msg);
  else if (msg.type === 'fault_injected') {
    addFaultLog('critical', `⚡ 故障注入: ${msg.fault.fault_type} [${msg.fault.severity}]`);
  } else if (msg.type === 'health_alert') {
    const a = msg.alert;
    const cls = a.severity === 'CRITICAL' || a.severity === 'FATAL' ? 'critical' : 'warn';
    addFaultLog(cls, `⚠ ${a.message}`);
  } else if (msg.type === 'init') {
    updateDashboard({ ...msg.data, type: 'telemetry', metrics: extractMetricsFromFull(msg.data) });
  }
}

// ── Dashboard update ────────────────────────────────────────────────────────
function updateDashboard(msg) {
  // Sim time
  const st = new Date(msg.sim_time);
  document.getElementById('sim-time').textContent = st.toISOString().replace('T', ' ').slice(0, 19);
  document.getElementById('elapsed').textContent = formatSeconds(msg.elapsed_s || 0);

  // Mode
  const modeEl = document.getElementById('sat-mode');
  modeEl.textContent = (msg.mode || 'normal').toUpperCase();
  modeEl.className = `mode-badge mode-${(msg.mode || 'normal').toLowerCase()}`;

  // Subsystem status
  const ssMap = msg.subsystem_status || {};
  updateSubsystem('power', ssMap.power || 'nominal');
  updateSubsystem('adcs', ssMap.adcs || 'nominal');
  updateSubsystem('thermal', ssMap.thermal || 'nominal');
  updateSubsystem('ttc', ssMap.ttc || 'nominal');
  updateSubsystem('gnss', ssMap.gnss || 'nominal');
  updateSubsystem('payload', ssMap.payload || 'nominal');

  // Metrics
  const m = msg.metrics || {};
  setMetric('m-bus-v', m.power_bus_voltage, 1);
  setMetric('m-bus-i', m.power_bus_current, 2);
  setMetric('m-bat-v', m.power_battery_v, 2);
  setMetric('m-bat-i', m.power_battery_i, 2);
  setMetric('m-soc', m.power_soc != null ? (m.power_soc * 100) : null, 1);
  document.getElementById('m-eclipse').textContent = m.power_in_eclipse ? '阴影区' : '光照区';
  setMetric('m-gnss-sats', m.gnss_sats, 0);

  // Charts
  const t = st.toLocaleTimeString();
  pushChart(chartPower,   t, [m.power_bus_voltage, m.power_bus_current]);
  pushChart(chartSolar,   t, [m.power_solar_1, m.power_solar_2, m.power_soc != null ? m.power_soc * 100 : null]);
  pushChart(chartAttitude,t, [m.adcs_att_x, m.adcs_att_y, m.adcs_att_z]);
  pushChart(chartWheels,  t, [m.adcs_wheel_x, m.adcs_wheel_y, m.adcs_wheel_z, m.adcs_wheel_s]);
  pushChart(chartThermal, t, [m.thermal_battery1, m.thermal_solar_panel_x, m.thermal_star_tracker]);
  pushChart(chartOmega,   t, [m.adcs_omega_x, m.adcs_omega_y, m.adcs_omega_z]);

  // Active faults
  updateActiveFaults(msg.active_faults || []);
}

function extractMetricsFromFull(data) {
  // Extract metrics from full state snapshot (init message)
  const tl = data.telemetry || {};
  const get = (pid, field) => {
    const f = tl[pid];
    if (!f) return null;
    const v = (f.fields || {})[field];
    return typeof v === 'number' ? v : null;
  };
  return {
    power_bus_voltage: get('0x0826', 'ZTMD214-母线电压'),
    power_bus_current: get('0x0826', 'ZTMD215-母线电流'),
    power_solar_1: get('0x0821', 'ZTMS001-太阳电池阵1电流'),
    power_solar_2: get('0x0821', 'ZTMS002-太阳电池阵2电流'),
    power_battery_v: get('0x3030', '蓄电池电压'),
    power_battery_i: get('0x3030', '蓄电池电流'),
    power_soc: get('0x0826', '_physics_soc'),
    adcs_att_x: get('0x090D', '_physics_attitude_x'),
    adcs_att_y: get('0x090D', '_physics_attitude_y'),
    adcs_att_z: get('0x090D', '_physics_attitude_z'),
    adcs_omega_x: get('0x090D', 'ZTMK018-角速度X'),
    adcs_omega_y: get('0x090D', 'ZTMK019-角速度Y'),
    adcs_omega_z: get('0x090D', 'ZTMK020-角速度Z'),
    adcs_wheel_x: get('0x090D', 'ZTMK032-X轮转速'),
    adcs_wheel_y: get('0x090D', 'ZTMK033-Y轮转速'),
    adcs_wheel_z: get('0x090D', 'ZTMK034-Z轮转速'),
    adcs_wheel_s: get('0x090D', 'ZTMK035-S轮转速'),
    thermal_battery1: get('0x0823', 'ZTMS211-蓄电池测温1'),
    thermal_solar_panel_x: get('0x0823', 'ZTMS213-+X展开式帆板温度'),
    thermal_star_tracker: get('0x0823', 'ZTMS215-星敏A机箱耳片温度'),
    gnss_sats: get('0x09F5', 'ZTMG003-L1卫星数'),
  };
}

// ── Helpers ────────────────────────────────────────────────────────────────
const STATUS_LABELS = { nominal: '正常', degraded: '降级', failed: '故障', unknown: '未知' };
const STATUS_CLASS  = { nominal: 'badge-nominal', degraded: 'badge-degraded', failed: 'badge-failed', unknown: 'badge-unknown' };

function updateSubsystem(name, status) {
  const el = document.getElementById(`ss-${name}`);
  if (!el) return;
  const badge = el.querySelector('.ss-badge');
  badge.textContent = STATUS_LABELS[status] || status;
  badge.className = `ss-badge ${STATUS_CLASS[status] || 'badge-unknown'}`;
}

function setMetric(id, value, decimals) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = value != null ? value.toFixed(decimals) : '--';
}

function formatSeconds(s) {
  s = Math.floor(s);
  if (s < 60) return s + 's';
  if (s < 3600) return Math.floor(s/60) + 'm' + (s%60) + 's';
  return Math.floor(s/3600) + 'h' + Math.floor((s%3600)/60) + 'm';
}

function addFaultLog(cls, msg) {
  const el = document.getElementById('fault-log');
  const div = document.createElement('div');
  div.className = `log-entry ${cls}`;
  div.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
  el.insertBefore(div, el.firstChild);
  if (el.children.length > 200) el.removeChild(el.lastChild);
}

function addCmdLog(cls, msg) {
  const el = document.getElementById('cmd-log');
  const div = document.createElement('div');
  div.className = `log-entry ${cls}`;
  div.textContent = msg;
  el.insertBefore(div, el.firstChild);
  if (el.children.length > 100) el.removeChild(el.lastChild);
}

function updateActiveFaults(faults) {
  const el = document.getElementById('active-faults-list');
  if (!faults || faults.length === 0) { el.textContent = '无'; return; }
  el.innerHTML = '';
  for (const f of faults) {
    const div = document.createElement('div');
    div.className = 'active-fault-item';
    div.innerHTML = `<span>${f.fault_type} <small style="color:#8b949e">${f.fault_id}</small></span>
      <span class="active-fault-remove" title="移除故障" onclick="removeFault('${f.fault_id}')">✕</span>`;
    el.appendChild(div);
  }
}

// ── Chart setup ─────────────────────────────────────────────────────────────
const COLORS = ['#58a6ff','#3fb950','#f0883e','#d29922','#8957e5','#f85149','#56d364'];
const chartDefaults = {
  type: 'line',
  options: {
    animation: false,
    responsive: true,
    maintainAspectRatio: false,
    plugins: { legend: { labels: { color: '#8b949e', font: { size: 10 } } } },
    scales: {
      x: { ticks: { color: '#8b949e', maxTicksLimit: 6, font: { size: 9 } }, grid: { color: '#21262d' } },
      y: { ticks: { color: '#8b949e', font: { size: 9 } }, grid: { color: '#21262d' } },
    },
    elements: { point: { radius: 0 }, line: { borderWidth: 1.5, tension: 0.1 } },
  }
};

function makeChart(id, labels, datasets) {
  const ctx = document.getElementById(id).getContext('2d');
  return new Chart(ctx, {
    ...chartDefaults,
    data: {
      labels: [],
      datasets: datasets.map((d, i) => ({
        label: d.label,
        data: [],
        borderColor: COLORS[i % COLORS.length],
        backgroundColor: 'transparent',
      })),
    },
  });
}

function pushChart(chart, label, values) {
  chart.data.labels.push(label);
  if (chart.data.labels.length > MAX_POINTS) chart.data.labels.shift();
  for (let i = 0; i < chart.data.datasets.length; i++) {
    chart.data.datasets[i].data.push(values[i] ?? null);
    if (chart.data.datasets[i].data.length > MAX_POINTS) chart.data.datasets[i].data.shift();
  }
  chart.update('none');
}

const chartPower    = makeChart('chart-power',    [], [{label:'母线V'},{label:'母线A'}]);
const chartSolar    = makeChart('chart-solar',    [], [{label:'阵1电流A'},{label:'阵2电流A'},{label:'SOC%'}]);
const chartAttitude = makeChart('chart-attitude', [], [{label:'Roll'},{label:'Pitch'},{label:'Yaw'}]);
const chartWheels   = makeChart('chart-wheels',   [], [{label:'X轮'},{label:'Y轮'},{label:'Z轮'},{label:'S轮'}]);
const chartThermal  = makeChart('chart-thermal',  [], [{label:'电池℃'},{label:'帆板℃'},{label:'星敏℃'}]);
const chartOmega    = makeChart('chart-omega',    [], [{label:'ωX'},{label:'ωY'},{label:'ωZ'}]);

// ── Fault catalog ────────────────────────────────────────────────────────────
let faultCatalog = [];

async function loadFaultCatalog() {
  const r = await fetch('/api/faults/catalog');
  faultCatalog = await r.json();
  const sel = document.getElementById('fault-select');
  sel.innerHTML = '<option value="">-- 选择故障类型 --</option>';
  const groups = {};
  for (const f of faultCatalog) {
    if (!groups[f.subsystem]) groups[f.subsystem] = [];
    groups[f.subsystem].push(f);
  }
  for (const [sub, faults] of Object.entries(groups)) {
    const og = document.createElement('optgroup');
    og.label = sub;
    for (const f of faults) {
      const opt = document.createElement('option');
      opt.value = f.id;
      opt.textContent = `${f.name} [${f.severity}]`;
      og.appendChild(opt);
    }
    sel.appendChild(og);
  }
  sel.onchange = () => {
    const f = faultCatalog.find(x => x.id === sel.value);
    document.getElementById('fault-desc').textContent = f ? f.description : '';
  };
}

async function injectFault() {
  const sel = document.getElementById('fault-select');
  const faultType = sel.value;
  if (!faultType) { alert('请选择故障类型'); return; }
  const r = await fetch('/api/faults/inject', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({fault_type: faultType}),
  });
  const data = await r.json();
  addCmdLog('warn', `注入故障: ${faultType} → ${data.status}`);
}

async function removeFault(faultId) {
  await fetch('/api/faults/remove', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({fault_id: faultId}),
  });
  addCmdLog('ok', `移除故障: ${faultId}`);
}

async function clearAllFaults() {
  const r = await fetch('/api/faults/all', { method: 'DELETE' });
  const data = await r.json();
  addCmdLog('ok', `已清除 ${data.removed} 个活跃故障`);
  addFaultLog('ok', `✅ 已清除所有活跃故障`);
}

// ── Commands ─────────────────────────────────────────────────────────────────
async function sendCmd(action, value) {
  addCmdLog('prompt', `> ${action}: ${value}`);
  const r = await fetch('/api/commands', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({
      target_subsystem: 'satellite',
      action: action,
      parameters: {value: value},
      issued_by: 'operator',
    }),
  });
  const data = await r.json();
  addCmdLog('response', `  ← ${JSON.stringify(data)}`);
}

async function sendManualCmd() {
  const input = document.getElementById('cmd-input');
  const text = input.value.trim();
  if (!text) return;
  const parts = text.split(':');
  const action = parts[0].trim();
  const value = parts.slice(1).join(':').trim();
  await sendCmd(action, value);
  input.value = '';
}

// ── Simulation controls ──────────────────────────────────────────────────────
async function togglePause() {
  isPaused = !isPaused;
  const btn = document.getElementById('pause-btn');
  await fetch('/api/simulation/control', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action: isPaused ? 'pause' : 'resume', value: 0}),
  });
  btn.textContent = isPaused ? '▶ 继续' : '⏸ 暂停';
  addCmdLog('info', isPaused ? '仿真已暂停' : '仿真已继续');
}

async function setSpeed(v) {
  await fetch('/api/simulation/control', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action: 'set_speed', value: parseFloat(v)}),
  });
  addCmdLog('info', `仿真速度: ${v}x`);
}

// ── Init ─────────────────────────────────────────────────────────────────────
window.onload = () => {
  connectWS();
};
