# 路存（Waycache）—— 二路组相联片上缓存控制器

路存是一套可综合的二路组相联片上缓存控制器硬件设计与验证工程，配套仿真激励、综合零锁存器检验及中文观测工作台。

## 硬件规格

- **地址空间**：14 位字地址（覆盖 16384 个 32 位字，对应 64 KB 字节寻址）
  - 高 8 位（`[13:6]`）：行标记
  - 中间 4 位（`[5:2]`）：组号（共 16 组）
  - 低 2 位（`[1:0]`）：行内字偏移（每行 4 个 32 位字，即 16 字节）
- **相联度**：2 路组相联（每组路零、路一并行比对标记，共 32 个缓存行、128 个 32 位字）
- **默认策略**：写分配 + 写回缓冲 + 组内最近最少用替换 + 按位四字节写掩码合并
- **维护与守望**：支持按地址精准失效、全片脏行扫描冲刷、下级慢存异常应答粘性锁存与握手超时自动撤退

## 目录结构

- `rtl/`：13 个可综合硬件设计文件（地址译码、标记阵列、数据阵列、替换决策、命中仲裁、写回缓冲、回填状态机、维护引擎、性能计数、总线守望、奇偶校验、双通道隔离壳与顶层控制器）
- `tb/`：6 套自检仿真激励（均配套黄金参考主存逐字对照）
- `scripts/`：仿真、综合、成批裁决、邻核隔离与联检脚本
- `configs/profiles/`：24 组微架构行为配置方案
- `configs/batch_jobs/`：成批轨检的 6 份单作业配置（α/β/γ 合法，ways/timing/repl 三份非法）
- `configs/batch_assemblies/`：7 套合装样本清单（6 套合装 + 1 套纯单份对照，含坏份头/中/尾排位）
- `policies/`：两套裁定规则策略包 `batch_allred`（连坐清空）与 `batch_cut`（只剔坏份）及持久化锚点 `active_rule`
- `data/scenarios/`：24 套验证场景轨迹数据
- `harness/` 与 `backend/`：结构化检验解析、成批裁决引擎/三钩子/双脚本 oracle 与接口服务（端口 `13500`）
- `frontend/`：十三页中文观测工作台（端口 `8500`），「成批轨检」为专用裁决页

## 快速启动与验证

```bash
docker compose up -d --build
```

启动后访问观测工作台：`http://127.0.0.1:8500`

在容器内运行完整联合检验（六套仿真 + 逻辑综合零锁存检查）：

```bash
docker compose exec api sh /app/scripts/run_verify_all.sh
```

## 成批轨检：三份配置作业合装的规则裁决

「成批轨检页」把三份微架构配置作业一次性装入同一合装名单合跑，其中可混入非法配置参数份。页面输出的**合格作业名集合**由两套互斥规则之一裁决，单份作业独立轨检的原有通过规矩保持不变：

| 规则 | 标识 | 裁决语义 | 黄金主存过关名册 |
| --- | --- | --- | --- |
| 连坐清空 | `batch_allred` | 名单中任一作业非法或轨检未过，合格名集合**退为空集**；其余作业即便单跑亮绿也不得留名 | 同步为空，不替集合外任何作业冒名报过 |
| 只剔坏份 | `batch_cut` | 仅剔除非法/不合格作业名，其余自身合格的作业按装入顺序保留，与坏份排位无关 | 与留下的名单等长、同序、同名，逐份零失配 |

规则解析优先级：CLI 参数 > 环境变量 `BATCH_RULE` > `data/runs/batch_state/active_rule`（运行态）> `policies/active_rule`（策略锚点）> 内置默认 `batch_allred`。切换时两个锚点原子同写，**全新进程冷启动**复查仍遵同一规则。

### 七套样本与对立台账

| 样本 | 构成与排位 | allred 集合 | cut 集合 |
| --- | --- | --- | --- |
| `single_legal_alpha` | 纯单份 α 对照 | `[阿尔法]` | `[阿尔法]` |
| `mix_2ok_1bad_head` | α、β 合法 + 非法 ways，坏份在头部 | `∅` | `[阿尔法, 贝塔]` |
| `mix_2ok_1bad_mid` | α、β 合法 + 非法 ways，坏份在正中 | `∅` | `[阿尔法, 贝塔]` |
| `mix_2ok_1bad_tail` | α、β 合法 + 非法 ways，坏份在尾部 | `∅` | `[阿尔法, 贝塔]` |
| `mix_1ok_2bad_legal_head` | 非法 repl/timing + 合法 γ 居首 | `∅` | `[伽马]` |
| `mix_1ok_2bad_legal_mid` | 非法 ways/timing + 合法 γ 居中 | `∅` | `[伽马]` |
| `mix_1ok_2bad_legal_tail` | 非法 ways/timing + 合法 γ 居尾 | `∅` | `[伽马]` |

同一份「两份合法掺一份非法」样本在两规则下交出**截然相反的台账**（空表 vs 两份合法名）；全部 6 组合装在连坐下一概为空，只剔坏份下绝不因坏份排位挤出好作业。

### 三个真实接线的钩子

- `harness/batch_rules.py::assembly_bypass_hook`：合装旁路钩，是页面名集合的**唯一裁决咽喉**——各份作业先按原规矩独立轨检，raw 自报名单不得直通页面。
- `harness/batch_hooks.py::golden_roster_hook`：黄金主存过关名册钩，严格按裁决集合逐份生成名册并校验等长同序同名、零失配。
- `harness/batch_hooks.py::neighbor_listen_hook` / `read_dual_bypass_name_set`：邻核名单旁听钩，只读 `data/sessions/neighbor_core` 独立会话命名空间，绝不读合装台账；双核隔墙页旁路读数每次重新读盘。

邻核槽位只跑合法单份作业 `job_alpha.cfg`，其名集合与双路命中记录在合装前后经 sha256 指纹比对完全一致；双核隔墙页旁路名集合经 2 线程 × 120/150 轮 `threading.Barrier` 并发取样确认签名与名集合全程稳定。

### 一键总验收与两套独立脚本

两项交付条件必须同时成立：① 名集合紧贴规则且 A/B 两套独立轨检脚本一致复现；② 时序采样波形门与综合无锁存门双双亮绿。

```bash
# 一键总验收：两规则各跑脚本 A/B 并交叉比对 → 7 样本 oracle 自检
# → 规则对调与 6 排位不变性 → 切对面规则 + 冷启动复查 → 邻核隔离
# → 波形门（run_basic + WAVE 行数）→ 综合门（yosys 零 latch/零 loop）
sh scripts/run_batch_acceptance.sh        # 成功末尾打印 BATCH_ACCEPTANCE_PASS

sh scripts/run_batch_ruling.sh batch_allred   # 脚本 A：harness.batch_cli 裁决矩阵 → BATCH_TRACK_SCRIPT_A_PASS
sh scripts/run_batch_ledger.sh batch_cut      # 脚本 B：scripts/batch_ledger_audit.py 零依赖独立第二实现 → BATCH_TRACK_SCRIPT_B_PASS
sh scripts/switch_batch_rule.sh batch_cut     # 切换规则并以全新进程 show-rule 冷启动复查
sh scripts/run_neighbor_isolation.sh          # 邻核发布 + 双线程取样 + 指纹/旁听/命中比对 → NEIGHBOR_ISOLATION_PASS
sh scripts/gate_waveform.sh                   # WAVE_GATE_PASS
sh scripts/gate_synth.sh                       # SYNTH_GATE_PASS
```

证据产物：`data/runs/batch_acceptance_report.json`（总验收）、`batch_matrix_a.json` 与 `batch_matrix_b.json`（两脚本矩阵，零分歧）、`batch_ledgers/<样本>__<规则>.json`（14 份台账）、`batch_jobs/<code>.log`（6 份单作业轨检日志）、`neighbor_isolation_report.json`。

### 页面与 API

打开 `http://127.0.0.1:8500/batch`（导航「校验与综合 → 成批轨检」）：顶部可在两套规则间分段切换（立即持久化并刷新当前样本台账）；醒目的合格名集合面板在空集 ∅ 态与名 chips 之间整表对调；逐作业表展示排位、配置非法参数、联检终评、13 条双路命中轨迹与黄金校验和、本轮裁决徽章；黄金名册表与名集合逐份对应；下方为 7 样本 × 两规则对照矩阵（点击行载入样本）、总验收证据卡、邻核并发取样卡以及既有六套硬件轨检台账。「双核隔墙」页顶部新增旁路名集合条带，展示邻核会话读数与签名。

接口（经 nginx `/api/` 或直连 `:13500`）：

- `GET /api/batch/policies`、`POST /api/batch/rule {"rule":"batch_cut"}`
- `GET /api/batch/assemblies`
- `GET/POST /api/batch/ledger?assembly=mix_2ok_1bad_mid&rule=batch_allred`
- `GET /api/batch/matrix?rule=batch_cut`
- `GET /api/batch/acceptance`
- `GET /api/neighbor/bypass`、`GET /api/neighbor/sample?rounds=120&threads=2`、`GET /api/neighbor/report`
- `GET /api/dual` 的响应新增 `bypass_name_set / bypass_signature / bypass_source_session`

### 无 root 本机沙箱的 EDA 工具链

容器镜像内已自带 `iverilog` 与 `yosys`。在没有 root、无法 apt 安装的本机沙箱中，`scripts/eda_env.sh` 会在各脚本启动时自动探测 `PATH` 中的工具，或用户态解包目录 `/tmp/eda`、`$HOME/.local/waycache-eda`、`/opt/waycache-eda`（通过 `apt-get download` + `dpkg-deb -x` 解包，含 `LD_LIBRARY_PATH` 与 ivl 目录软链修正），无需手动配置即可跑通波形门与综合门。Python 服务依赖建议使用虚拟环境（如 `/tmp/wcvenv`）安装 `backend/requirements.txt` 后以 `PYTHONPATH=/workspace:/workspace/backend python -m uvicorn app.main:app --port 13500` 启动；前端在 `frontend/` 下 `npm install`（可指定 `--cache /tmp/npm-cache`）后 `npm run dev` 或 `npm run build`。
