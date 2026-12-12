import React, { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Route, Routes, useNavigate } from "react-router-dom";

const NAV_GROUPS = [
  {
    group: "架构与查表",
    items: [
      { to: "/", label: "缓存概貌" },
      { to: "/decode", label: "地址分段" },
      { to: "/lookup", label: "双路命中" },
      { to: "/evict", label: "替换写回" },
    ],
  },
  {
    group: "写回与维护",
    items: [
      { to: "/refill", label: "慢存回填" },
      { to: "/maint", label: "清行冲刷" },
      { to: "/watchdog", label: "总线守望" },
      { to: "/dual", label: "双核隔墙" },
    ],
  },
  {
    group: "校验与综合",
    items: [
      { to: "/batch", label: "成批轨检" },
      { to: "/waves", label: "时序采样" },
      { to: "/synth", label: "综合净查" },
      { to: "/verdict", label: "联检终评" },
    ],
  },
];

async function requestView(path, method = "GET") {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: method === "POST" ? "{}" : undefined,
  });
  const body = await res.json();
  if (!res.ok) {
    throw new Error(body.subtitle || body.detail || "服务请求未能完成");
  }
  return body;
}

async function requestJson(path, method = "GET", body) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  let payload = null;
  try {
    payload = text ? JSON.parse(text) : null;
  } catch {
    payload = { raw: text };
  }
  if (!res.ok || (payload && payload.ok === false)) {
    throw new Error(payload?.error || payload?.detail || payload?.subtitle || `服务请求失败（HTTP ${res.status}）`);
  }
  return payload;
}

function TruthBadge({ ok, label }) {
  return (
    <span className={`truth-badge ${ok ? "is-ok" : "is-bad"}`}>
      <span className="truth-glyph">{ok ? "✓" : "✕"}</span>
      {label}
    </span>
  );
}

function BypassStrip({ data }) {
  const names = Array.isArray(data?.bypass_name_set) ? data.bypass_name_set : [];
  if (names.length === 0) return null;
  return (
    <div className="bypass-strip" aria-label="双核隔墙旁路名集合读数">
      <span className="bypass-tag">双核隔墙 · 旁路名集合</span>
      {names.map((name, i) => (
        <span className="bypass-name-chip" key={`${name}-${i}`}>{name}</span>
      ))}
      {data?.bypass_signature && (
        <span className="bypass-sig mono-cell" title="邻核会话名集合 sha256 前 16 位签名">
          sig {String(data.bypass_signature).slice(0, 16)}
        </span>
      )}
      {data?.bypass_source_session && (
        <span className="bypass-source">来源会话：{safeText(data.bypass_source_session)}</span>
      )}
    </div>
  );
}

function safeText(val) {
  if (val === null || val === undefined) return "—";
  const text = String(val).trim();
  if (!text) return "—";
  if (text.startsWith("{") || text.startsWith("[")) return "已过滤非展示内容";
  return text;
}

function cellBadgeClass(text) {
  if (text === "通过" || text === "合规" || text === "命中" || text === "全套通过" || text === "正常返回" || text === "已清除") {
    return "cell-pill tone-ok";
  }
  if (text === "未通过" || text === "异常" || text === "报错返回" || text === "超时触发" || text === "已锁存") {
    return "cell-pill tone-bad";
  }
  if (text === "缺失回填" || text === "缺失触发替换" || text === "整行回填" || text === "缺失") {
    return "cell-pill tone-warn";
  }
  return "";
}

function DataTable({ title, table }) {
  if (!table || !Array.isArray(table.headers) || !table.headers.length) return null;
  const rows = Array.isArray(table.rows) ? table.rows : [];
  return (
    <div className="sheet-block">
      {title && <h3 className="block-heading">{title}</h3>}
      <div className="table-scroll">
        <table className="spec-table">
          <thead>
            <tr>
              {table.headers.map((h, i) => (
                <th key={i}>{safeText(h)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr>
                <td colSpan={table.headers.length} className="empty-row">
                  暂无记录，可点击上方运行按钮采集最新结果
                </td>
              </tr>
            ) : (
              rows.map((row, rIdx) => (
                <tr key={rIdx}>
                  {row.map((cell, cIdx) => {
                    const txt = safeText(cell);
                    const badge = cellBadgeClass(txt);
                    const isMono = txt.startsWith("0x") || /^[01]{4}$/.test(txt);
                    return (
                      <td key={cIdx} className={isMono ? "mono-cell" : undefined}>
                        {badge ? <span className={badge}>{txt}</span> : txt}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function WaveChart({ tracks }) {
  if (!Array.isArray(tracks) || tracks.length === 0) return null;
  const sampleCount = tracks[0].values.length;
  const stepW = 16;
  const labelW = 104;
  const rowH = 38;
  const padTop = 24;
  const svgW = labelW + sampleCount * stepW + 18;
  const svgH = padTop + tracks.length * rowH + 14;

  const buildPath = (values, baseY) => {
    if (!values.length) return "";
    const highY = baseY - 18;
    const lowY = baseY;
    let d = `M ${labelW} ${values[0] ? highY : lowY}`;
    for (let i = 0; i < values.length; i++) {
      const y = values[i] ? highY : lowY;
      const x1 = labelW + i * stepW;
      const x2 = x1 + stepW;
      if (i > 0 && values[i] !== values[i - 1]) {
        d += ` L ${x1} ${y}`;
      }
      d += ` L ${x2} ${y}`;
    }
    return d;
  };

  return (
    <div className="sheet-block">
      <h3 className="block-heading">节拍阶梯波形图（时钟上升沿采样）</h3>
      <div className="wave-scroll">
        <svg width={svgW} height={svgH} className="wave-svg" role="img" aria-label="缓存控制信号阶梯波形">
          {Array.from({ length: sampleCount + 1 }).map((_, idx) => {
            const x = labelW + idx * stepW;
            const major = idx % 4 === 0;
            return (
              <g key={idx}>
                <line
                  x1={x}
                  y1={padTop - 8}
                  x2={x}
                  y2={svgH - 8}
                  stroke={major ? "#D7CAB8" : "#EFE7DB"}
                  strokeWidth={major ? "1" : "0.75"}
                />
                {major && idx < sampleCount && (
                  <text x={x + 2} y={14} className="wave-tick">
                    {tracks[0].cycles[idx]}
                  </text>
                )}
              </g>
            );
          })}
          {tracks.map((tr, idx) => {
            const baseY = padTop + idx * rowH + 26;
            return (
              <g key={tr.label}>
                <text x={8} y={baseY - 4} className="wave-label">
                  {tr.label}
                </text>
                <path
                  d={buildPath(tr.values, baseY)}
                  fill="none"
                  stroke={tr.color || "#7C1D35"}
                  strokeWidth="2.1"
                  strokeLinejoin="miter"
                />
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}

function StatusBanner({ status, busy }) {
  if (busy) return <span className="status-tag tone-busy">正在执行校验</span>;
  if (status === "pass") return <span className="status-tag tone-ok">核验通过</span>;
  if (status === "fail") return <span className="status-tag tone-bad">发现异常</span>;
  return <span className="status-tag tone-neutral">就绪</span>;
}

function ViewPage({ endpoint, title, allowRun = true, runLabel = "重新运行验证", secondaryTitle }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const fetchData = useCallback(
    async (method) => {
      setBusy(true);
      setErr("");
      try {
        const res = await requestView(endpoint, method);
        setData(res);
      } catch (e) {
        setErr(String(e.message || e));
      } finally {
        setBusy(false);
      }
    },
    [endpoint]
  );

  useEffect(() => {
    fetchData("GET");
  }, [fetchData]);

  return (
    <article className="workspace-sheet">
      <div className="sheet-header">
        <div>
          <div className="sheet-title-row">
            <h2>{safeText(data?.title || title)}</h2>
            <StatusBanner status={data?.status} busy={busy} />
          </div>
          <p className="sheet-subtitle">{safeText(data?.subtitle || "正在读取硬件状态与仿真记录")}</p>
        </div>
        <div className="sheet-actions">
          <button type="button" className="btn-ghost" disabled={busy} onClick={() => fetchData("GET")}>
            刷新视图
          </button>
          {allowRun && (
            <button type="button" className="btn-primary" disabled={busy} onClick={() => fetchData("POST")}>
              {busy ? "执行中…" : runLabel}
            </button>
          )}
        </div>
      </div>

      {err && <div className="error-strip">{safeText(err)}</div>}

      {Array.isArray(data?.metrics) && data.metrics.length > 0 && (
        <div className="metric-grid">
          {data.metrics.map((m, idx) => (
            <div key={idx} className={`metric-tile tone-${m.tone || "neutral"}`}>
              <span className="metric-label">{safeText(m.label)}</span>
              <strong className="metric-value">{safeText(m.value)}</strong>
            </div>
          ))}
        </div>
      )}

      {Array.isArray(data?.highlights) && data.highlights.length > 0 && (
        <div className="highlights-card">
          <span className="highlights-tag">硬件要点</span>
          <ul>
            {data.highlights.map((line, i) => (
              <li key={i}>{safeText(line)}</li>
            ))}
          </ul>
        </div>
      )}

      <BypassStrip data={data} />

      <WaveChart tracks={data?.wave_tracks} />
      <DataTable title="主明细表" table={data?.table} />
      <DataTable title={secondaryTitle || "补充明细"} table={data?.secondary_table} />
    </article>
  );
}

function DecodePage() {
  const [addrInput, setAddrInput] = useState("0x000D");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const queryAddr = useCallback(async (val) => {
    setBusy(true);
    setErr("");
    try {
      const res = await requestView(`/api/decode?addr=${encodeURIComponent(val)}`, "GET");
      setData(res);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    queryAddr("0x000D");
  }, [queryAddr]);

  const onSubmit = (e) => {
    e.preventDefault();
    queryAddr(addrInput);
  };

  const quickAddrs = ["0x000C", "0x000D", "0x004C", "0x0088", "0x003C", "0x012B"];

  return (
    <article className="workspace-sheet">
      <div className="sheet-header">
        <div>
          <div className="sheet-title-row">
            <h2>{safeText(data?.title || "地址分段")}</h2>
            <StatusBanner status={data?.status} busy={busy} />
          </div>
          <p className="sheet-subtitle">{safeText(data?.subtitle || "输入十四位字地址实时切分标记、组号与行内字位")}</p>
        </div>
      </div>

      <form className="decode-bar" onSubmit={onSubmit}>
        <label htmlFor="addr-field">输入字地址</label>
        <input
          id="addr-field"
          type="text"
          value={addrInput}
          onChange={(e) => setAddrInput(e.target.value)}
          placeholder="例如 0x004C"
        />
        <button type="submit" className="btn-primary" disabled={busy}>
          切分地址
        </button>
        <div className="quick-chips">
          {quickAddrs.map((q) => (
            <button
              key={q}
              type="button"
              className="chip-btn"
              onClick={() => {
                setAddrInput(q);
                queryAddr(q);
              }}
            >
              {q}
            </button>
          ))}
        </div>
      </form>

      <div className="bit-ruler" aria-label="十四位字地址位段标尺">
        <div className="bit-seg seg-tag">
          <span>位 13 至 6 · 高八位标记</span>
          <strong>{data?.metrics?.[1]?.value || "0x00"}</strong>
        </div>
        <div className="bit-seg seg-set">
          <span>位 5 至 2 · 四位组号</span>
          <strong>{data?.metrics?.[2]?.value || "第 3 组"}</strong>
        </div>
        <div className="bit-seg seg-off">
          <span>位 1 至 0 · 行内字位</span>
          <strong>{data?.metrics?.[3]?.value || "字位 1"}</strong>
        </div>
      </div>

      {err && <div className="error-strip">{safeText(err)}</div>}

      {Array.isArray(data?.metrics) && (
        <div className="metric-grid">
          {data.metrics.map((m, idx) => (
            <div key={idx} className={`metric-tile tone-${m.tone || "neutral"}`}>
              <span className="metric-label">{safeText(m.label)}</span>
              <strong className="metric-value">{safeText(m.value)}</strong>
            </div>
          ))}
        </div>
      )}

      {Array.isArray(data?.highlights) && (
        <div className="highlights-card">
          <span className="highlights-tag">切分说明</span>
          <ul>
            {data.highlights.map((line, i) => (
              <li key={i}>{safeText(line)}</li>
            ))}
          </ul>
        </div>
      )}

      <DataTable title="典型访问地址分段样本" table={data?.table} />
    </article>
  );
}

// ---------------------------------------------------------------------------
// 成批轨检页：三份配置作业合装的规则裁决（连坐清空 / 只剔坏份）
// ---------------------------------------------------------------------------

const RULE_SOURCE_LABELS = {
  cli: "接口显式指定",
  env: "环境变量 BATCH_RULE",
  runtime_state_file: "运行态状态文件 data/runs/batch_state/active_rule",
  policy_anchor_file: "策略锚点 policies/active_rule",
  builtin_default: "内置默认 batch_allred",
};

const ASSEMBLY_GROUPS = [
  { kind: "single_control", label: "纯单份独立对照（原有通过规矩不变）" },
  { kind: "mix_2_legal_1_illegal", label: "两份合法 + 一份非法（坏份位于头部 / 正中 / 尾部）" },
  { kind: "mix_1_legal_2_illegal", label: "一份合法 + 两份非法（合法作业位于头部 / 正中 / 尾部）" },
];

const BATCH_COMMANDS = [
  { desc: "一键总验收：A/B 两套脚本交叉 + 波形门 + 综合门 + 冷启动 + 邻核", cmd: "sh scripts/run_batch_acceptance.sh" },
  { desc: "轨检脚本 A：harness 裁决矩阵（内置 oracle 自检）", cmd: "sh scripts/run_batch_ruling.sh batch_allred" },
  { desc: "轨检脚本 B：零依赖独立台账审计（第二实现）", cmd: "sh scripts/run_batch_ledger.sh batch_cut" },
  { desc: "切换裁定规则并以全新进程冷启动复查", cmd: "sh scripts/switch_batch_rule.sh batch_cut" },
  { desc: "邻核隔离发布 + 双线程并发取样 + 指纹比对", cmd: "sh scripts/run_neighbor_isolation.sh" },
];

function Pill({ tone = "neutral", children }) {
  return <span className={`cell-pill tone-${tone}`}>{children}</span>;
}

function HitMiniTable({ hits }) {
  if (!Array.isArray(hits) || hits.length === 0) {
    return <p className="hit-empty">非法配置作业不执行轨检轨迹，无双路命中记录。</p>;
  }
  const headers = ["#", "操作", "地址", "标记", "组", "偏移", "命中路", "回读 / 写入", "核对"];
  return (
    <div className="table-scroll hit-table-scroll">
      <table className="spec-table hit-table">
        <thead>
          <tr>{headers.map((h) => <th key={h}>{h}</th>)}</tr>
        </thead>
        <tbody>
          {hits.map((h, i) => (
            <tr key={i}>
              <td className="mono-cell">{safeText(h.idx)}</td>
              <td className="mono-cell">{safeText(h.op)}</td>
              <td className="mono-cell">{safeText(h.addr)}</td>
              <td className="mono-cell">{safeText(h.tag)}</td>
              <td className="mono-cell">{safeText(h.set)}</td>
              <td className="mono-cell">{safeText(h.off)}</td>
              <td>
                {h.hit === "1"
                  ? <Pill tone="ok">命中·路{safeText(h.way)}</Pill>
                  : <Pill tone="warn">缺失·路{safeText(h.way)}</Pill>}
              </td>
              <td className="mono-cell">{safeText(h.rdata || h.wdata || "—")}</td>
              <td>{h.ok === "1" ? <span className="truth-glyph is-ok">✓</span> : <span className="truth-glyph is-bad">✕</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function QualifiedSetPanel({ ledger }) {
  const names = Array.isArray(ledger?.qualified_names) ? ledger.qualified_names : [];
  const codes = Array.isArray(ledger?.qualified_codes) ? ledger.qualified_codes : [];
  const audit = ledger?.ruling_audit || {};
  const empty = names.length === 0;
  const consistency = ledger?.consistency || {};
  return (
    <section className={`batch-set-panel ${empty ? "is-empty" : "is-filled"}`} aria-live="polite">
      <div className="batch-set-head">
        <span className="batch-set-kicker">成批轨检页 · 合格作业名集合</span>
        <span className={`status-tag ${ledger?.rule === "batch_allred" ? "tone-bad" : "tone-ok"}`}>
          {safeText(ledger?.rule_label)} · {safeText(ledger?.rule_mark)}
        </span>
      </div>

      {empty ? (
        <div className="batch-empty-set">
          <div className="batch-empty-glyph" aria-hidden="true">∅</div>
          <div className="batch-empty-body">
            <div className="batch-empty-title">空集：合格作业名集合退为空表</div>
            <p className="batch-set-semantics">{safeText(audit.rule_semantics || "当前规则裁决结果为空")}</p>
            {Array.isArray(audit.bad_jobs) && audit.bad_jobs.length > 0 && (
              <p className="batch-empty-bad">
                触发坏份（{audit.bad_count}）：
                {audit.bad_jobs.map((b) => (
                  <span key={b.code} className="batch-bad-name-chip">
                    {safeText(b.name)} <code>{safeText(b.code)}</code>
                  </span>
                ))}
              </p>
            )}
            <p className="batch-roster-note">
              其余作业即便各自单跑亮绿也不在集合内留名；黄金主存过关名册同步为空，不替集合外任何作业冒名报过。
            </p>
          </div>
        </div>
      ) : (
        <div className="batch-name-chips">
          {names.map((name, i) => (
            <div className="batch-name-chip" key={`${name}-${i}`}>
              <span className="batch-name-order">{i + 1}</span>
              <div className="batch-name-text">
                <strong>{safeText(name)}</strong>
                <code>{safeText(codes[i] || "")}</code>
              </div>
              <span className="batch-name-evidence">双路命中 / 联检终评 / 黄金对读均过关</span>
            </div>
          ))}
        </div>
      )}

      <div className="batch-set-foot">
        <TruthBadge ok={consistency.roster_matches_set === true} label="黄金名册与集合等长、同序、同名" />
        <TruthBadge ok={consistency.no_claim_outside_set === true} label="无集合外作业在本轮冒名过关" />
        <TruthBadge ok={consistency.name_set_is_ruled === true} label="名集合严格等于规则裁决结果" />
      </div>
    </section>
  );
}

function JobAdjudicationTable({ ledger }) {
  const jobs = Array.isArray(ledger?.jobs) ? ledger.jobs : [];
  const codeInSet = (code) => (ledger?.qualified_codes || []).includes(code);
  const rulingCell = (job) => {
    if (codeInSet(job.code)) {
      return <Pill tone="ok">集合留名</Pill>;
    }
    if (!job.config_valid || job.verdict === "INVALID_CONFIG") {
      return ledger.rule === "batch_allred"
        ? <Pill tone="bad">非法份 · 触发连坐</Pill>
        : <Pill tone="bad">非法份 · 剔出集合</Pill>;
    }
    if (job.standalone_qualified) {
      return <Pill tone="bad">合法好作业 · 连坐排除</Pill>;
    }
    return <Pill tone="warn">{safeText(job.verdict || "未合格")}</Pill>;
  };

  return (
    <div className="sheet-block">
      <h3 className="block-heading">逐份作业：单份独立轨检 → 本轮规则裁决（单份通过规矩未改动）</h3>
      <div className="table-scroll">
        <table className="spec-table batch-job-table">
          <thead>
            <tr>
              <th>排位</th>
              <th>装入作业</th>
              <th>配置校验</th>
              <th>联检终评</th>
              <th>双路命中摘要与轨迹</th>
              <th>黄金主存对读</th>
              <th>本轮裁决</th>
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => {
              const s = job.summary || {};
              const g = job.golden;
              return (
                <tr key={`${job.slot}-${job.code}`} className={codeInSet(job.code) ? "row-in-set" : "row-out-set"}>
                  <td className="mono-cell batch-slot-cell">
                    <span className="batch-slot-num">{Number(job.slot) + 1}</span>
                    {job.manifest_role === "legal" && <Pill tone="ok">合法</Pill>}
                    {job.manifest_role === "illegal" && <Pill tone="bad">非法</Pill>}
                  </td>
                  <td>
                    <div className="batch-job-name">{safeText(job.name)}</div>
                    <code className="batch-job-code">{safeText(job.code)}</code>
                    <div className="batch-job-ref mono-cell">{safeText(job.job_ref)}</div>
                  </td>
                  <td>
                    {job.config_valid ? (
                      <>
                        <Pill tone="ok">参数合规</Pill>
                        <div className="batch-config-line mono-cell">
                          ways={safeText(job.config?.ways)} sets={safeText(job.config?.sets)}
                          line={safeText(job.config?.line_words)} lat={safeText(job.config?.mem_latency)}
                        </div>
                        <div className="batch-config-line mono-cell">
                          {safeText(job.config?.repl)} / {safeText(job.config?.write_policy)}
                          {job.config?.write_alloc ? ` / ${safeText(job.config.write_alloc)}` : ""}
                        </div>
                      </>
                    ) : (
                      <div className="batch-illegal-list">
                        {job.illegal_params.map((p, i) => (
                          <span key={i} className="batch-illegal-item">⚠ {safeText(p)}</span>
                        ))}
                      </div>
                    )}
                  </td>
                  <td>
                    {job.verdict === "PASS" && <Pill tone="ok">PASS</Pill>}
                    {job.verdict === "INVALID_CONFIG" && <Pill tone="bad">INVALID_CONFIG</Pill>}
                    {job.verdict === "TRACK_FAIL" && <Pill tone="bad">TRACK_FAIL</Pill>}
                  </td>
                  <td>
                    {job.config_valid ? (
                      <>
                        <div className="batch-hit-summary mono-cell">
                          请求 {safeText(s.req)} · 读命中 {safeText(s.rd_hit)} · 写命中 {safeText(s.wr_hit)} · 缺失 {safeText(s.miss)}
                        </div>
                        <div className="batch-hit-summary mono-cell">
                          写回 {safeText(s.wb)} · 维护 {safeText(s.maint)} · 冲突 {safeText(s.conflict)} · 错误 {safeText(s.errors)} · 拍数 {safeText(s.cycles)}
                        </div>
                        <details className="hit-details">
                          <summary>查看 {Array.isArray(job.dual_hits) ? job.dual_hits.length : 0} 条双路命中轨迹</summary>
                          <HitMiniTable hits={job.dual_hits} />
                        </details>
                      </>
                    ) : (
                      <span className="batch-muted">配置非法，轨检模型按规矩拒绝执行</span>
                    )}
                  </td>
                  <td>
                    {g ? (
                      <>
                        <div>{g.pass ? <Pill tone="ok">对读零失配</Pill> : <Pill tone="bad">{safeText(g.mismatches)} 处失配</Pill>}</div>
                        <div className="batch-config-line mono-cell">{safeText(g.checked_words)} 字 · sum {safeText(g.checksum)}</div>
                        <div className="batch-config-line mono-cell">digest {safeText(String(g.digest || "").slice(0, 16))}</div>
                      </>
                    ) : (
                      <span className="batch-muted">未对读</span>
                    )}
                  </td>
                  <td>{rulingCell(job)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function GoldenRosterTable({ ledger }) {
  const roster = Array.isArray(ledger?.golden_roster) ? ledger.golden_roster : [];
  return (
    <div className="sheet-block">
      <h3 className="block-heading">黄金主存过关名册钩 · 与名集合逐份双射（同长 / 同序 / 同名）</h3>
      <div className="table-scroll">
        <table className="spec-table batch-roster-table">
          <thead>
            <tr>
              <th>名册序</th>
              <th>作业 code</th>
              <th>作业名称</th>
              <th>装入槽位</th>
              <th>对读字数</th>
              <th>失配</th>
              <th>校验和</th>
              <th>指纹</th>
              <th>名册结论</th>
            </tr>
          </thead>
          <tbody>
            {roster.length === 0 ? (
              <tr>
                <td colSpan={9} className="empty-row batch-roster-empty">
                  名册为空：当前裁决集合不含任何作业，黄金主存不对集合外作业出具过关记录（连坐清空时的预期台账）
                </td>
              </tr>
            ) : (
              roster.map((r, i) => (
                <tr key={`${r.code}-${i}`}>
                  <td className="mono-cell">{i + 1}</td>
                  <td className="mono-cell">{safeText(r.code)}</td>
                  <td>{safeText(r.name)}</td>
                  <td className="mono-cell">{Number(r.slot ?? -1) + 1}</td>
                  <td className="mono-cell">{safeText(r.checked_words)}</td>
                  <td className="mono-cell">{safeText(r.mismatches)}</td>
                  <td className="mono-cell">{safeText(r.checksum)}</td>
                  <td className="mono-cell">{safeText(String(r.digest || "").slice(0, 16))}</td>
                  <td>{r.golden_pass ? <Pill tone="ok">逐份吻合</Pill> : <Pill tone="bad">名册残缺</Pill>}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CompareMatrix({ cmp, activeRule, selectedId, onSelect }) {
  const allred = cmp?.allred?.entries || [];
  const cut = cmp?.cut?.entries || [];
  const cutById = Object.fromEntries(cut.map((e) => [e.assembly_id, e]));
  const allById = Object.fromEntries(allred.map((e) => [e.assembly_id, e]));
  const ids = allred.length ? allred.map((e) => e.assembly_id) : cut.map((e) => e.assembly_id);

  const SetCell = ({ codes, names, active }) => {
    const empty = !codes || codes.length === 0;
    return (
      <td className={`batch-set-cell ${active ? "is-active-rule-col" : ""}`}>
        {empty ? (
          <span className="batch-inline-empty">∅ 空集</span>
        ) : (
          <div className="batch-set-cell-inner">
            {codes.map((c, i) => (
              <span className="batch-code-chip" key={c} title={names?.[i] || c}>{c}</span>
            ))}
            <span className="batch-set-names">{(names || []).join("、")}</span>
          </div>
        )}
      </td>
    );
  };

  return (
    <div className="sheet-block">
      <h3 className="block-heading">
        七套样本 × 两套规则台账对照
        <span className="block-heading-note">（点击任意行载入该样本；描边列为页面当前生效规则）</span>
      </h3>
      <div className="table-scroll">
        <table className="spec-table batch-compare-table">
          <thead>
            <tr>
              <th>合装样本</th>
              <th>坏份代码</th>
              <th className={activeRule === "batch_allred" ? "col-active-head" : ""}>连坐清空 batch_allred</th>
              <th className={activeRule === "batch_cut" ? "col-active-head" : ""}>只剔坏份 batch_cut</th>
              <th>双脚本一致性</th>
            </tr>
          </thead>
          <tbody>
            {ids.map((aid) => {
              const a = allById[aid];
              const c = cutById[aid];
              const meta = a || c;
              const selected = aid === selectedId;
              return (
                <tr
                  key={aid}
                  className={`compare-row ${selected ? "row-selected" : ""}`}
                  onClick={() => onSelect(aid)}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onSelect(aid); } }}
                >
                  <td>
                    <div className="batch-compare-title">{safeText(meta.assembly_title || aid)}</div>
                    <code className="batch-job-code">{safeText(aid)}</code>
                  </td>
                  <td>
                    {(meta.bad_codes || []).length === 0
                      ? <Pill tone="neutral">无坏份（单份对照）</Pill>
                      : meta.bad_codes.map((b) => <span className="batch-bad-code-chip" key={b}>{safeText(b)}</span>)}
                  </td>
                  <SetCell codes={a?.qualified_codes} names={a?.qualified_names} active={activeRule === "batch_allred"} />
                  <SetCell codes={c?.qualified_codes} names={c?.qualified_names} active={activeRule === "batch_cut"} />
                  <td>
                    {a?.consistency_ok && c?.consistency_ok
                      ? <Pill tone="ok">A/B 台账一致</Pill>
                      : <Pill tone="bad">存在分歧</Pill>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="batch-matrix-foot">
        矩阵由 <code>GET /api/batch/matrix?rule=…</code> 现场复现并落盘
        <code>data/runs/batch_matrix_a.json</code>（脚本 A）与独立脚本 B 的
        <code>data/runs/batch_matrix_b.json</code>；同一样本在两规则下整表对调，排位不影响裁决。
      </p>
    </div>
  );
}

function AcceptanceCard({ report, onRefresh }) {
  if (!report || report.available === false) {
    return (
      <article className="workspace-sheet batch-evidence-sheet">
        <h3 className="block-heading">总验收证据</h3>
        <div className="highlights-card">
          <span className="highlights-tag">尚未生成验收报告</span>
          <ul><li>请在仓库根目录执行 <code>sh scripts/run_batch_acceptance.sh</code>，完成两套脚本交叉、硬件门、冷启动与邻核隔离后，点击“刷新验收报告”。</li></ul>
        </div>
        <div className="sheet-actions"><button type="button" className="btn-ghost" onClick={onRefresh}>刷新验收报告</button></div>
      </article>
    );
  }
  const gates = report.hardware_gates || {};
  const cc = Array.isArray(report.cross_compare) ? report.cross_compare : [];
  const pInv = report.position_invariance || {};
  const cs = report.cold_start_switch || {};
  const ni = report.neighbor_isolation || {};
  const checks = [
    { ok: report.pass === true, label: `总验收标记 BATCH_ACCEPTANCE_PASS（${report.finished_at || "—"}）` },
    { ok: (report.sample_counts?.total_sets || 0) >= 4, label: `合装+单份样本 ${report.sample_counts?.total_sets ?? "—"} 套（合装 ${report.sample_counts?.combined ?? "—"} / 单份 ${report.sample_counts?.single_control ?? "—"}，要求 ≥ ${report.sample_counts?.min_required ?? 4}）` },
    { ok: report.rule_flip?.opposite_ledgers === true, label: `规则对调台账相反：${report.rule_flip?.sample}（allred ${JSON.stringify(report.rule_flip?.allred_codes || [])} ↔ cut ${JSON.stringify(report.rule_flip?.cut_codes || [])}）` },
    { ok: cs.ok === true, label: `冷启动切换至 ${cs.opposite || "对面规则"} 后全新进程复查仍遵同一规则` },
    { ok: gates.waveform_gate_green === true, label: `时序采样波形门亮绿（SIM_PASS + WAVE ${gates.wave_samples ?? 0} 行）` },
    { ok: gates.synth_gate_green === true && gates.latch_hits === 0 && gates.loop_hits === 0, label: `综合净查无锁存门亮绿（cells=${gates.total_cells ?? "—"}，latch=${gates.latch_hits ?? "—"}，loop=${gates.loop_hits ?? "—"}）` },
    { ok: ni.report_pass === true, label: `邻核隔离报告通过（并发取样 / 指纹 / 旁听 / 命中记录）` },
  ];
  return (
    <article className="workspace-sheet batch-evidence-sheet">
      <div className="sheet-header">
        <div>
          <div className="sheet-title-row">
            <h2>交付条件总验收</h2>
            {report.pass
              ? <span className="status-tag tone-ok">BATCH_ACCEPTANCE_PASS</span>
              : <span className="status-tag tone-bad">验收存在失败项</span>}
          </div>
          <p className="sheet-subtitle">两项独立交付条件同时成立：名集合紧贴规则且 A/B 两套脚本一致复现；波形门与综合无锁存门双双亮绿。</p>
        </div>
        <div className="sheet-actions">
          <button type="button" className="btn-ghost" onClick={onRefresh}>刷新证据</button>
        </div>
      </div>

      <div className="accept-check-grid">
        {checks.map((c, i) => (
          <div key={i} className={`accept-check ${c.ok ? "is-ok" : "is-bad"}`}>
            <span className="truth-glyph">{c.ok ? "✓" : "✕"}</span>
            <span>{c.label}</span>
          </div>
        ))}
      </div>

      <div className="sheet-block">
        <h3 className="block-heading">两套独立轨检脚本交叉比对</h3>
        <div className="table-scroll">
          <table className="spec-table">
            <thead><tr><th>规则</th><th>脚本 A 样本数</th><th>脚本 B 样本数</th><th>比对样本</th><th>台账分歧</th></tr></thead>
            <tbody>
              {cc.map((row) => (
                <tr key={row.rule}>
                  <td><Pill tone="accent" >{safeText(row.rule)}</Pill></td>
                  <td className="mono-cell">{safeText(row.a_sample_count)}</td>
                  <td className="mono-cell">{safeText(row.b_sample_count)}</td>
                  <td className="mono-cell">{safeText(row.compared_samples)}</td>
                  <td>{Array.isArray(row.mismatches) && row.mismatches.length === 0 ? <Pill tone="ok">0 处分歧</Pill> : <Pill tone="bad">{safeText(JSON.stringify(row.mismatches))}</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="sheet-block">
        <h3 className="block-heading">六组合装排位不变性（坏份 / 合法份置于头、中、尾）</h3>
        <div className="table-scroll">
          <table className="spec-table">
            <thead><tr><th>组合样本</th><th>连坐清空集合</th><th>只剔坏份集合（code）</th><th>裁决</th></tr></thead>
            <tbody>
              {Object.entries(pInv).map(([aid, row]) => (
                <tr key={aid}>
                  <td><code className="batch-job-code">{safeText(aid)}</code></td>
                  <td>{(row.allred || []).length === 0 ? <span className="batch-inline-empty">∅ 空集</span> : safeText(JSON.stringify(row.allred))}</td>
                  <td>{(row.cut || []).map((c) => <span className="batch-code-chip" key={c}>{safeText(c)}</span>)}</td>
                  <td>{row.ok ? <Pill tone="ok">排位无关</Pill> : <Pill tone="bad">排位敏感</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {Array.isArray(report.failures) && report.failures.length > 0 && (
        <div className="error-strip">验收失败项：{report.failures.map((f) => safeText(f)).join("；")}</div>
      )}
      <p className="batch-matrix-foot">
        初始规则 <code>{safeText(report.initial_rule)}</code>（来源 {safeText(report.initial_rule_source)}）·
        开始 {safeText(report.started_at)} · 结束 {safeText(report.finished_at)} ·
        报告文件 <code>data/runs/batch_acceptance_report.json</code>
      </p>
    </article>
  );
}

function NeighborCard({ report, sample, sampling, onSample, onGoDual }) {
  const checks = report?.checks || {};
  const checkItems = [
    { ok: checks.bypass_concurrent_stable === true, label: `双线程并发取样维持原貌（${checks.bypass_samples ?? "—"} 次读数，签名唯一）` },
    { ok: checks.neighbor_fingerprint_unchanged === true, label: "邻核会话三份产物 sha256 指纹合装前后完全一致" },
    { ok: checks.neighbor_listen_matches_baseline === true, label: "邻核名单旁听钩读数等于基线单合法名" },
    { ok: checks.neighbor_hit_records_unchanged === true, label: "邻核双路命中记录未受本轮合装波及" },
    { ok: checks.dual_bypass_read_matches === true, label: "双核隔墙旁路名集合读数与基线吻合" },
    { ok: checks.concurrent_batch_scripts_pass === true, label: "并发执行的 A/B 合装脚本子进程均成功" },
  ];
  return (
    <article className="workspace-sheet batch-evidence-sheet">
      <div className="sheet-header">
        <div>
          <div className="sheet-title-row">
            <h2>邻核槽位隔离 · 双核隔墙并发取样</h2>
            {report?.pass ? <span className="status-tag tone-ok">NEIGHBOR_ISOLATION_PASS</span> : <span className="status-tag tone-neutral">暂无报告</span>}
          </div>
          <p className="sheet-subtitle">邻核仅跑合法单份作业 job_alpha；其合格名集合与双路命中记录处于独立会话命名空间，不参与合装裁决台账。</p>
        </div>
        <div className="sheet-actions">
          <button type="button" className="btn-ghost" onClick={onGoDual}>前往双核隔墙页</button>
          <button type="button" className="btn-primary" disabled={sampling} onClick={onSample}>
            {sampling ? "双线程取样中…" : "双线程并发取样（120×2）"}
          </button>
        </div>
      </div>

      <div className="accept-check-grid">
        {checkItems.map((c, i) => (
          <div key={i} className={`accept-check ${c.ok ? "is-ok" : "is-bad"}`}>
            <span className="truth-glyph">{c.ok ? "✓" : "?"}</span>
            <span>{c.label}</span>
          </div>
        ))}
      </div>

      {checks.fingerprint_before && (
        <div className="fingerprint-grid">
          <div><span className="metric-label">指纹前 name_set / hit_records / meta</span>
            <code>{checks.fingerprint_before.name_set} · {checks.fingerprint_before.hit_records} · {checks.fingerprint_before.meta}</code>
          </div>
          <div><span className="metric-label">指纹后 name_set / hit_records / meta</span>
            <code>{checks.fingerprint_after?.name_set} · {checks.fingerprint_after?.hit_records} · {checks.fingerprint_after?.meta}</code>
          </div>
        </div>
      )}

      {sample && (
        <div className={`sample-result ${sample.stable ? "is-stable" : "is-unstable"}`}>
          <div className="sheet-title-row">
            <strong>实时并发取样结果</strong>
            <Pill tone={sample.stable ? "ok" : "bad"}>{sample.stable ? "签名/名集合全程稳定" : "检测到快照漂移"}</Pill>
            <span className="batch-muted mono-cell">{sample.threads} 线程 × {sample.rounds_per_thread} 轮 = {sample.total_samples} 样本</span>
          </div>
          <div className="batch-name-chips">
            {(sample.baseline_names || []).map((n) => (
              <span className="bypass-name-chip" key={n}>{n} <code>{(sample.baseline_codes || [])[0] || ""}</code></span>
            ))}
          </div>
          <p className="batch-matrix-foot">
            不同签名数：{sample.distinct_signatures?.length ?? "—"}；不同名集合数：{sample.distinct_name_sets?.length ?? "—"}；
            签名 {safeText((sample.distinct_signatures || ["—"])[0])}
          </p>
        </div>
      )}
    </article>
  );
}

function LegacyBatchSheet({ data }) {
  if (!data) return null;
  return (
    <article className="workspace-sheet">
      <div className="sheet-header">
        <div>
          <div className="sheet-title-row">
            <h2>{safeText(data.title || "成批轨检（既有六套硬件激励）")}</h2>
            <StatusBanner status={data.status} busy={false} />
          </div>
          <p className="sheet-subtitle">{safeText(data.subtitle || "六套黄金主存仿真激励的原有单份执行规矩保持不变")}</p>
        </div>
      </div>
      {Array.isArray(data.metrics) && data.metrics.length > 0 && (
        <div className="metric-grid">
          {data.metrics.map((m, idx) => (
            <div key={idx} className={`metric-tile tone-${m.tone || "neutral"}`}>
              <span className="metric-label">{safeText(m.label)}</span>
              <strong className="metric-value">{safeText(m.value)}</strong>
            </div>
          ))}
        </div>
      )}
      <DataTable title="六套硬件轨检主明细表（原有口径，未被合装规则改动）" table={data.table} />
      <DataTable title="补充明细" table={data.secondary_table} />
    </article>
  );
}

export function BatchPage() {
  const navigate = useNavigate();
  const ledgerRef = useRef(null);
  const [policies, setPolicies] = useState(null);
  const [rule, setRule] = useState("batch_allred");
  const [assemblies, setAssemblies] = useState([]);
  const [selectedId, setSelectedId] = useState("mix_2ok_1bad_mid");
  const [ledger, setLedger] = useState(null);
  const [cmp, setCmp] = useState({ allred: null, cut: null });
  const [acceptance, setAcceptance] = useState(null);
  const [neighborReport, setNeighborReport] = useState(null);
  const [sample, setSample] = useState(null);
  const [legacy, setLegacy] = useState(null);
  const [loadingLedger, setLoadingLedger] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [sampling, setSampling] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [err, setErr] = useState("");

  const loadLedger = useCallback(async (aid, rid) => {
    setLoadingLedger(true);
    setErr("");
    try {
      const data = await requestJson(
        `/api/batch/ledger?assembly=${encodeURIComponent(aid)}&rule=${encodeURIComponent(rid)}`
      );
      setLedger(data.ledger);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setLoadingLedger(false);
    }
  }, []);

  const loadEvidence = useCallback(async () => {
    const [acc, nb, leg, ma, mc] = await Promise.all([
      requestJson("/api/batch/acceptance").catch((e) => ({ available: false, error: String(e) })),
      requestJson("/api/neighbor/report").catch(() => ({ available: false })),
      requestJson("/api/batch").catch(() => null),
      requestJson("/api/batch/matrix?rule=batch_allred").catch(() => null),
      requestJson("/api/batch/matrix?rule=batch_cut").catch(() => null),
    ]);
    setAcceptance(acc);
    setNeighborReport(nb);
    setLegacy(leg);
    setCmp({ allred: ma, cut: mc });
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const pol = await requestJson("/api/batch/policies");
        setPolicies(pol);
        setRule(pol.active_rule);
        const asm = await requestJson("/api/batch/assemblies");
        setAssemblies(asm.assemblies || []);
        await loadEvidence();
        await loadLedger("mix_2ok_1bad_mid", pol.active_rule);
      } catch (e) {
        setErr(String(e.message || e));
      }
    })();
  }, [loadEvidence, loadLedger]);

  const switchRule = async (rid) => {
    if (rid === rule || switching) return;
    setSwitching(true);
    setErr("");
    try {
      const resp = await requestJson("/api/batch/rule", "POST", { rule: rid });
      setPolicies(resp);
      setRule(resp.active_rule);
      // 名集合台账紧贴新规则立即刷新；双规则对照矩阵与验收证据按显式规则
      // 拉取、与持久化当前规则无关，不在切换关键路径上阻塞按钮。
      await loadLedger(selectedId, resp.active_rule);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setSwitching(false);
    }
  };

  const selectAssembly = (aid) => {
    setSelectedId(aid);
    loadLedger(aid, rule);
    ledgerRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  };

  const runSample = async () => {
    setSampling(true);
    setErr("");
    try {
      setSample(await requestJson("/api/neighbor/sample?rounds=120&threads=2"));
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setSampling(false);
    }
  };

  const refreshAll = async () => {
    setRefreshing(true);
    setErr("");
    try {
      const pol = await requestJson("/api/batch/policies");
      setPolicies(pol);
      setRule(pol.active_rule);
      await Promise.all([loadEvidence(), loadLedger(selectedId, pol.active_rule)]);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setRefreshing(false);
    }
  };

  const selectedMeta = assemblies.find((a) => a.assembly_id === selectedId);
  const jobCount = ledger?.jobs?.length || 0;
  const qualifiedJobCount = (ledger?.jobs || []).filter((j) => j.standalone_qualified).length;
  const badCount = ledger?.ruling_audit?.bad_count || 0;
  const setCount = ledger?.qualified_names?.length || 0;
  const rosterOk = ledger?.consistency?.roster_matches_set === true;
  const neighborListenOk = neighborReport?.checks?.neighbor_listen_matches_baseline;

  return (
    <div className="batch-stack">
      <article className="workspace-sheet batch-main-sheet">
        <div className="sheet-header">
          <div>
            <div className="sheet-title-row">
              <h2>成批轨检 · 三份配置作业合装裁决</h2>
              {ledger?.consistency?.ok
                ? <span className="status-tag tone-ok">裁决台账一致</span>
                : <span className="status-tag tone-busy">{loadingLedger ? "正在逐份轨检…" : "台账校验中"}</span>}
            </div>
            <p className="sheet-subtitle">
              一次性装入三份微架构配置作业合跑（含非法参数份），合格作业名集合在「连坐清空」与「只剔坏份」两种对立规则下裁决；
              覆盖头 / 中 / 尾排位与单份独立对照共 7 套样本。
            </p>
          </div>
          <div className="sheet-actions">
            <button type="button" className="btn-ghost" disabled={refreshing || loadingLedger} onClick={refreshAll}>
              {refreshing ? "刷新中…" : "刷新页面台账"}
            </button>
          </div>
        </div>

        {err && <div className="error-strip">{safeText(err)}</div>}

        {/* 规则切换器：POST 持久化双锚点，CLI / 冷启动 / 两套脚本读取同一规则 */}
        <section className="batch-rule-switch" aria-label="裁定规则切换">
          {(policies?.policies || []).map((p) => {
            const active = p.policy_id === rule;
            return (
              <button
                key={p.policy_id}
                type="button"
                data-rule={p.policy_id}
                className={`rule-option ${active ? "active" : ""}`}
                disabled={switching}
                onClick={() => switchRule(p.policy_id)}
                aria-pressed={active}
              >
                <span className="rule-option-radio">{active ? "●" : "○"}</span>
                <span className="rule-option-body">
                  <span className="rule-option-name">{safeText(p.name)}
                    <code>{safeText(p.policy_id)}</code>
                  </span>
                  <span className="rule-option-desc">{safeText(p.description)}</span>
                  <span className="rule-option-file mono-cell">{safeText(p.policy_file || `policies/${p.policy_id}/policy.json`)}</span>
                </span>
              </button>
            );
          })}
        </section>
        <p className="rule-source-line mono-cell">
          当前生效规则：<strong>{safeText(rule)}</strong>（{safeText(policies?.active_label || ledger?.rule_label)}）
          · 解析来源：{safeText(RULE_SOURCE_LABELS[policies?.rule_source] || policies?.rule_source || ledger?.rule_source || "—")}
          · 切换同时写入 <code>policies/active_rule</code> 与 <code>data/runs/batch_state/active_rule</code>，冷启动新进程复查同规则
        </p>

        {/* 三个真实接线钩子的实时状态 */}
        <section className="hook-strip" aria-label="裁决钩子接线状态">
          <div className="hook-card">
            <span className="hook-name mono-cell">assembly_bypass_hook</span>
            <span className={ledger?.consistency?.name_set_is_ruled ? "hook-state is-ok" : "hook-state is-bad"}>
              {ledger?.consistency?.name_set_is_ruled ? "✓ 合装旁路唯一咽喉，raw 名单未直通" : "✕ 旁路钩异常"}
            </span>
          </div>
          <div className="hook-card">
            <span className="hook-name mono-cell">golden_roster_hook</span>
            <span className={rosterOk ? "hook-state is-ok" : "hook-state is-bad"}>
              {rosterOk ? "✓ 黄金名册与集合双射吻合" : "✕ 名册残缺或冒名"}
            </span>
          </div>
          <div className="hook-card">
            <span className="hook-name mono-cell">neighbor_listen_hook</span>
            <span className={neighborListenOk === true ? "hook-state is-ok" : neighborListenOk === false ? "hook-state is-bad" : "hook-state is-neutral"}>
              {neighborListenOk === true ? "✓ 邻核旁听只读独立会话，未被改写" : neighborListenOk === false ? "✕ 旁听钩读数偏离基线" : "· 待邻核报告加载"}
            </span>
          </div>
        </section>

        {/* 七套样本选择器 */}
        <section className="batch-picker" aria-label="合装样本选择">
          <h3 className="block-heading">合装样本（7 套，不少于 4 套的验收下限）</h3>
          {ASSEMBLY_GROUPS.map((g) => (
            <div key={g.kind} className="assembly-group">
              <span className="assembly-group-label">{g.label}</span>
              <div className="assembly-chip-row">
                {assemblies.filter((a) => a.kind === g.kind).map((a) => (
                  <button
                    key={a.assembly_id}
                    type="button"
                    className={`assembly-chip ${a.assembly_id === selectedId ? "active" : ""}`}
                    onClick={() => selectAssembly(a.assembly_id)}
                  >
                    <span className="assembly-chip-title">{safeText(a.title)}</span>
                    <code>{safeText(a.assembly_id)}</code>
                  </button>
                ))}
              </div>
            </div>
          ))}
        </section>

        <div ref={ledgerRef} className="batch-ledger-anchor">
          {ledger && (
            <>
              <div className="sheet-block batch-ledger-head">
                <h3 className="block-heading">
                  当前台账：{safeText(ledger.assembly_title)}
                  <span className="block-heading-note">
                    {safeText(ledger.assembly_id)} · 生成于 {safeText(ledger.generated_at)} · 执行脚本 {safeText(ledger.script)}
                  </span>
                </h3>
                {selectedMeta?.note && <p className="assembly-note">{safeText(selectedMeta.note)}</p>}
                <div className="load-order-bar">
                  <span className="load-order-label">装入顺序：</span>
                  {(selectedMeta?.slots || ledger.load_order.map((c, i) => ({ slot: i, job: `${c}.cfg`, role: "" }))).map((s, i) => {
                    const code = (s.job || "").replace(/\.cfg$/, "");
                    const job = ledger.jobs?.find((j) => j.code === code);
                    return (
                      <span key={`${s.slot}-${s.job}`} className={`load-slot ${job && !job.standalone_qualified ? "is-bad" : "is-ok"}`}>
                        <span className="load-slot-order">{i + 1}</span>
                        <span className="load-slot-name">{safeText(job?.name || code)}</span>
                        <code>{safeText(code)}</code>
                      </span>
                    );
                  })}
                </div>
              </div>

              <QualifiedSetPanel ledger={ledger} />

              <div className="metric-grid">
                <div className="metric-tile tone-accent">
                  <span className="metric-label">当前裁定规则</span>
                  <strong className="metric-value">{safeText(ledger.rule_label)}</strong>
                </div>
                <div className="metric-tile">
                  <span className="metric-label">装入作业槽位</span>
                  <strong className="metric-value">{jobCount} 份</strong>
                </div>
                <div className="metric-tile tone-ok">
                  <span className="metric-label">单份独立合格（原有规矩）</span>
                  <strong className="metric-value">{qualifiedJobCount} 份</strong>
                </div>
                <div className={`metric-tile ${badCount > 0 ? "tone-bad" : ""}`}>
                  <span className="metric-label">非法 / 未合格坏份</span>
                  <strong className="metric-value">{badCount} 份</strong>
                </div>
                <div className={`metric-tile ${setCount === 0 ? "tone-bad" : "tone-ok"}`}>
                  <span className="metric-label">裁决后合格名集合</span>
                  <strong className="metric-value">{setCount} 个名字</strong>
                </div>
                <div className={`metric-tile ${rosterOk ? "tone-ok" : "tone-bad"}`}>
                  <span className="metric-label">黄金主存过关名册</span>
                  <strong className="metric-value">{rosterOk ? "逐份吻合" : "核对异常"}</strong>
                </div>
              </div>

              <JobAdjudicationTable ledger={ledger} />
              <GoldenRosterTable ledger={ledger} />
            </>
          )}
          {loadingLedger && !ledger && <div className="empty-row">正在按装入顺序逐份执行独立轨检与黄金对读…</div>}
        </div>

        <CompareMatrix cmp={cmp} activeRule={rule} selectedId={selectedId} onSelect={selectAssembly} />

        <div className="commands-block sheet-block">
          <h3 className="block-heading">命令行复现（两套独立轨检脚本，少跑通一套不算交付）</h3>
          <div className="cmd-list">
            {BATCH_COMMANDS.map((c) => (
              <div key={c.cmd} className="cmd-row">
                <span className="cmd-desc">{safeText(c.desc)}</span>
                <code className="cmd-line">{safeText(c.cmd)}</code>
              </div>
            ))}
          </div>
        </div>
      </article>

      <AcceptanceCard report={acceptance} onRefresh={loadEvidence} />
      <NeighborCard
        report={neighborReport}
        sample={sample}
        sampling={sampling}
        onSample={runSample}
        onGoDual={() => navigate("/dual")}
      />
      <LegacyBatchSheet data={legacy} />
    </div>
  );
}

export default function App() {
  const navigate = useNavigate();

  return (
    <div className="page-frame">
      <header className="top-ruler">
        <div className="brand-block">
          <div className="brand-seal">路存</div>
          <div className="brand-meta">
            <h1>二路组相联片上缓存观测工作台</h1>
            <p>16 组 × 2 路 × 4 字/行 · 写回脏行缓冲 · 慢存突发回填 · 综合零锁存检验</p>
          </div>
        </div>
        <div className="ruler-right">
          <div className="spec-scale">
            <span>字宽 32 位</span>
            <span>字址 14 位</span>
            <span>容量 128 字</span>
          </div>
          <button
            type="button"
            className="btn-primary"
            onClick={() => navigate("/verdict")}
          >
            前往联检终评
          </button>
        </div>
      </header>

      <nav className="grouped-nav" aria-label="功能分区导航">
        {NAV_GROUPS.map((g) => (
          <div key={g.group} className="nav-cluster">
            <span className="cluster-title">{g.group}</span>
            <div className="cluster-tabs">
              {g.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.to === "/"}
                  className={({ isActive }) => (isActive ? "nav-tab active" : "nav-tab")}
                >
                  {item.label}
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>

      <main className="main-stage">
        <Routes>
          <Route
            path="/"
            element={
              <ViewPage
                endpoint="/api/overview"
                title="缓存概貌"
                allowRun={false}
                secondaryTitle="微架构配置方案目录（前十二组）"
              />
            }
          />
          <Route path="/decode" element={<DecodePage />} />
          <Route path="/lookup" element={<ViewPage endpoint="/api/lookup" title="双路命中" runLabel="运行基础读写验证" />} />
          <Route
            path="/evict"
            element={
              <ViewPage
                endpoint="/api/evict"
                title="替换写回"
                runLabel="运行冲突写回验证"
                secondaryTitle="写回缓冲逐字落盘记录"
              />
            }
          />
          <Route
            path="/refill"
            element={
              <ViewPage
                endpoint="/api/refill"
                title="慢存回填"
                runLabel="运行突发回填验证"
                secondaryTitle="多档慢存延迟检验方案"
              />
            }
          />
          <Route path="/maint" element={<ViewPage endpoint="/api/maint" title="清行冲刷" runLabel="运行维护冲刷验证" />} />
          <Route path="/watchdog" element={<ViewPage endpoint="/api/watchdog" title="总线守望" runLabel="运行异常守望验证" />} />
          <Route path="/dual" element={<ViewPage endpoint="/api/dual" title="双核隔墙" runLabel="运行双通道隔离验证" />} />
          <Route path="/batch" element={<BatchPage />} />
          <Route path="/waves" element={<ViewPage endpoint="/api/waves" title="时序采样" runLabel="重新采样仿真波形" />} />
          <Route path="/synth" element={<ViewPage endpoint="/api/synth" title="综合净查" runLabel="执行逻辑综合净查" />} />
          <Route path="/verdict" element={<ViewPage endpoint="/api/verdict" title="联检终评" runLabel="一键全量联检" />} />
        </Routes>
      </main>
    </div>
  );
}
