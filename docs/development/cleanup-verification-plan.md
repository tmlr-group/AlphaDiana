# AlphaDiana 结构清理与迁移验证方案

The experiment uses AlphaDiana-dev `main` at `e4ff4dca`. Run the [implementation checks](validation.md#structure-migrations) and review the [current preferences](structure.md) from the experiment branch.

## 1. 第一轮要回答的问题

清理后的路径能否帮助人和 agent 更快找到有权定义行为的模块？旧版与新版经支持入口运行时，是否对约定的输入给出相同的返回、失败、状态及下游产物？

| 观察到的事实 | 对试点的意义 |
| --- | --- |
| #329 修了一个真实错误。重试日志提到 timeout 可能把当前运行失败误判为有分数。修复涉及 `results/status.py`、`results/store.py` 及重新打开结果的测试。 | 用同一构造输入跑修复前的真实实现和当前基线，要求比较器准确指出评分状态及分数的差异。随后以 **已包含修复** 的当前 main 为迁移旧版。 |
| `review/workspace.py` 从 `research/storage.py` 继承 `WorkspaceStore`。Research 侧多个模块也继承该类，并使用 review 工作区及其契约。 | 选择共享存储做第一块结构迁移。它有真实的多个调用方、有状态和既有测试，能检验更清楚的归属是否保留实际行为。 |
| Core 安装版用 `alphadiana.command_api` 和 `alphadiana.evaluation_service.api` 加载 Diana。已检查的 Hebe 消费路径调用 Diana 的公开 capture 接口。 | wheel 实测覆盖公开加载入口，Python 内部导入的成功只回答源码层的问题。 |

相关工作为 #175 的实验质量门禁、#329 的评分状态修复，以及分支 `codex/organize-package-tree` 的结构尝试。复用各自已有的验证路径和案例。本轮实施计划以小批次迁移评估成本和收益。

## 2. 建议结构及跨系统接口

### 第一块结构迁移

```text
现状
research/* ──→ research/storage.py ←── review/workspace.py
research/* ──→ review/workspace.py 和 review 的公共契约

提案
research/* ─────→ results/review/
                  workspace.py   评审和案例决策
                  storage.py     共享 SQLite 事务、版本检查和持久化
                  contracts.py   同一工作区的校验规则
Core GUI ──────→ evaluation_service/api.py ──→ Diana provider
```

`research/storage.py` 已经使用 `review/contracts.py` 和 `ReviewConflict`，单搬存储会留下反向依赖。建议将 review 实现和共享存储一同归到 `results/review/`，research 继续拥有自身业务决策。逐个校验调用者和公开导入，如有依赖旧导入的消费者，保留同一实现对象的薄导出。数据库 schema、原有位置 `.research-workspace/review.sqlite3`、失败类型与时机作为验收契约。删除共享模块会让两边重新实现事务与版本规则，这正是它应当存在的理由。如果迁移需要改变事务协议，协议改动另行评审。

| 边界 | 复用的接口和归属 | 必须守住的行为 | 验证谁在真正消费 |
| --- | --- | --- | --- |
| Core CLI → Diana | `alphadiana.command_api`，`COMMAND_API_VERSION`。Core 持有命令交互，Diana 持有配置校验与运行语义。 | 参数、默认值、退出码、报错和交付物。 | 已安装的 Core CLI 驱动旧、新 Diana wheel。至少检查 `validate` 和使用保存结果的 `analyzer`。 |
| Core GUI → Diana | `alphadiana.evaluation_service.api`，`DASHBOARD_API_VERSION` 和 `REVIEW_API_VERSION`，provider 导出的服务与模型。 | provider 加载、HTTP 状态及响应、工作区隔离、数据库持久化和关闭语义。 | 用已安装的 Core GUI 分别调用旧、新 provider 的 `POST /api/research/rubrics` 和 `GET /api/research/rubrics`。按现有 review 测试构造 rubric 和请求 ID。写入后重启并读回。同一请求重放不增加记录，同 ID 换内容返回 409。 |
| Diana → Apollo 适配器 → Diana | `integrations/apollo/adapter.py` 的 `ApolloAgent.solve(task, sandbox)` 接受现有 `BenchmarkTask`，返回现有 `AgentResponse`。 | 任务/结果身份、公开输入边界、错误映射和可读轨迹。 | 触及该接口才启用兼容测试，使用受支持的 Apollo provider。可单独记录保存响应测试和真实 provider 验收。 |
| Diana capture → Hebe | `alphadiana.harness.capture` 导出的 `TrainingCapture` 与原有版本接口。Hebe 的 `integrations/diana/capture.py` 是已核对过的消费者样本。 | 保持公开导入、版本、记录顺序、token 与 logprob 的对应，以及畸形记录的拒绝。 | 触及 capture 时用批准组合安装真实 Hebe 消费端验收。读取成功、产生的训练样本正确、真实训练执行分别记录。 |
| 旧版 / 新版 → 验证程序 | 各自安装的包执行相同操作，返回原有响应并输出实际产物。验证程序负责对照差异。 | 两边分别启动，原始输入和各自输出可追溯，效果一致性可逐项判断。 | 用旧、新生产入口和真实读取器。为缺字段、同分异物、状态差异各放一个会被拒绝的用例。 |

AlphaCore 继续维护项目已采用的共享开发 Skill 绑定。Diana 持有项目自己的运行命令、验收数据与可观察行为。其余系统按上述实际消费边界管理兼容性。共享验证工具可以等第二个系统实际复用以后再提取。

## 3. 可参考的实现骨架

```text
第一批拟新增的执行面
  scripts/validation/compare_saved_runs.py     # 在两套安装环境执行现有入口
  tests/contracts/test_saved_run_migration.py  # 过、拒绝、历史反例三类检查
  docs/development/validation.md              # 两条用户路径及如何重跑、清理、找证据
后续有对应使用面时
  tests/models/evaluation_job.tla             # 作业状态模型与配套 TLC 配置
  tests/proofs/latest_attempt/                # 当前样本选择规范、证明与 Lean 参考程序
  tests/ui/evaluation_jobs.ts                  # 真实 GUI 的可达操作与性质
```

两个独立进程各用自己的非 editable 安装，从源码树外启动，清除 `PYTHONPATH` 并禁用用户 site-packages。每个进程启动后在导入边界检查实际加载的 `alphadiana.__file__` 和相关 provider 模块均在本侧预期的安装目录。日志记录解析后的模块路径与本侧 wheel 和同一批准 Core 版本，来源不符或缺失时停止本次检查。先复制同一组输入到各自独占的目录，再通过真实入口产生状态记录、退出行为和产物。适配代码负责从既有 JSON/HTTP/API 和真实文件读出双方记录，保持字段是否存在、原有类型和顺序。第一版直接支持一条保存结果路径，两个安装版使用同一个 driver。只有调用面确实变化才新增适配器。

下面的函数展示两段 driver 如何接到现有接口。每个解释器内各调用一次对应的操作，外层保存退出与异常结果，清点并通过真实 reader 检查输出。已有结果原始文件在调用前后直接比较字节。#329 历史负控用 `test_timeout_status.py` 的同一失败输入，由两侧各自的 `ResultStore.append_error` 写入，再用 `read_score_outcome` 读回。修复前 `57053039` 预期读到 `valid_scored, 0.0, false`，基线 `e4ff4dca` 预期读到 `runtime_error, null, null`。重评分和导出使用另一份包含任务字段的有效夹具。

```python
from pathlib import Path

from alphadiana import api
from alphadiana.results import artifacts
from alphadiana.scorer import numeric


def read_score_outcome(source: Path) -> dict:
    """Read the one recorded attempt used by the historical control."""
    (row,) = artifacts.Artifacts(source).records(latest=True)
    return {key: row[key] for key in ("score_status", "score", "correct")}


def export_rescored_run(source: Path, output_dir: Path) -> dict:
    """Use Diana's installed consumer and scorer to write a fresh report."""
    saved = artifacts.Artifacts(source)
    original = saved.records(latest=True)
    rescored = saved.rescore(
        numeric.NumericScorer(), output=output_dir / "rescored.jsonl"
    )
    api.analyzer(rescored).export(output_dir / "report", formats=("svg",))
    return {"original": original, "rescored": rescored.records(latest=True)}
```

下方是**比较核心**的参考代码。它比较已经从入口读到的文档和文件，外层负责真实双跑、证据收集和至少一个必需产物的校验。文档在适配处已经按原有契约解析，允许的易变字段由用例显式定义并单独测试。以下严格模式用于首批确定性样例。

```python
from pathlib import Path


def require_same_value(expected, observed, field="result"):
    """Compare typed JSON values and report the first divergent path."""
    if type(expected) is not type(observed):
        raise AssertionError(
            f"{field}: expected {type(expected).__name__}, "
            f"received {type(observed).__name__}"
        )
    if isinstance(expected, dict):
        if expected.keys() != observed.keys():
            missing = expected.keys() - observed.keys()
            extra = observed.keys() - expected.keys()
            raise AssertionError(
                f"{field}: missing {sorted(missing)!r}, extra {sorted(extra)!r}"
            )
        for key, value in expected.items():
            require_same_value(value, observed[key], f"{field}.{key}")
    elif isinstance(expected, list):
        if len(expected) != len(observed):
            raise AssertionError(f"{field}: {len(expected)} != {len(observed)} items")
        for index, (before, after) in enumerate(zip(expected, observed)):
            require_same_value(before, after, f"{field}[{index}]")
    elif expected != observed:
        raise AssertionError(f"{field}: expected {expected!r}, received {observed!r}")


def require_same_file(old_path: Path, new_path: Path, label: str) -> None:
    """Check actual bytes when the consumer relies on bytes being identical."""
    if old_path.read_bytes() != new_path.read_bytes():
        raise AssertionError(f"{label}: consumed file bytes differ")
```

- JSON 保留列表顺序，核对对象的全部预期字段和实际类型。原始文件的字节属于契约时直接比较字节，语义文件则由实际消费者读取后比对所用字段。分别核对产物集合、读取路径与内容。采用用户数据时，公开报告脱敏，私有检查产物按项目权限保留。
- 为保存结果用例列出允许变动的具体字段。对 `artifact_origin`、`rescoring.source`、manifest 的 `rescored_from` 和报告 `sources` 中的路径，先断言其解析后指向本侧预期对象，再以本侧目录为根比较相对位置，并用真实读取器核对对象的内容。对 `rescoring.created_at`，核对时间格式与运行区间。报告 `sources` 中随派生文件编码变化的既有摘要只保留在原始输出中。用预期路径绑定实际文件，经真实读取器逐项比对内容与顺序。其余字段默认严格比较。更换路径指向另一份同分文件应当被拒绝。
- 在用例中明确随机选择、外部回复和工作目录归属。随机 job ID 可变时，验证同一 job 在提交、状态和取消三个操作中仍指向同一对象。未知字段进入差异报告。需要浮点容差时按字段批准，单列 ID、排序、Top-K 等离散结果做精确断言。
- 正式验收从真实入口取得退出码、错误类型或协议错误码、提交前后状态以及下游读取内容。分别记录通过、失败和未验证。缺必需产物或操作未走到，禁止通过。正向校准要求两边各自满足明确的预期输出，避免两边因同一环境错误失败后被误判为对齐。同分异物或旧失败变成新成功按已声明的契约判失败。提交号用于定位可复现的安装版本。摘要、计数、成功退出和文件存在只可作为辅助线索，验收由代码在上述边界检查真实内容与行为。
- 每条验收行记录检查范围、输入来源、实际运行的阶段、安装版本、命令、预期、实得和证据位置。若申报覆盖模型到 judge 的端到端等价，程序须逐项核对该用例的必经阶段及实际读取的产物。必需阶段缺失时，将该验收标记为未验证，阻止总验收通过。

## 4. 四个 Skill 的职责和工作流

| Skill | 输入与判断 | 持有的产物 |
| --- | --- | --- |
| `improve-codebase-architecture` | 当前树、真实调用链、找错位置的例子。定位维护成本和所有受影响调用方。 | 有源码依据的归属提案、前后调用图、应重跑的入口。 |
| `codebase-design` | 第一条真实调用路径和现有类型。优先复用已有入口，评估删除一个模块会否把复杂度推回调用方。 | 接口表及其顺序、失败、副作用、兼容条件。 |
| `write-clear-code` | 接口表、项目的结构偏好、已有 owner 与测试。 | 小批次变更，公开入口的契约检查，归属说明和各项实际证据。 |
| `code-review` | 固定的 base/head、真实调用者及可重跑证据。 | 独立只读审查和裁定，逐项核对 Spec 与 Standards，记录发现、覆盖缺口和后续复核结果。 |

Lauren Tan 的做法按以下顺序进入项目工作流。

1. **把重复意见写进代码。** 先复现一类实际错误，再改 API 消除错误选项。需要工具拦截的边界，用已有 `tests/contracts/test_structure_owners.py` 或当前 lint 机制检查可观察约束。给错误调用一个最小反例，报错指出受支持入口，同时退出现有坏示例。
2. **维护 feature map 和实际 driver。** 首批记录“重新打开并导出保存结果”和“写入并重新打开评审 rubric”。接入 UI 探索时补充“提交、查看与取消作业”。每条给出启动、就绪检查、按用户入口执行、预期可见状态或副作用、证据位置和清理方式。操作与验收用同一 driver 重跑，清理保留日志和对照产物。目录导航用包的 owner map，用户操作用 feature map，彼此链接。
3. **按风险跑互补的验证。** 普通修复复现原失败。移动或重写行为走真实双跑。共享状态触发 TLC 与实现轨迹检查。稳定纯规则可以加 Lean。影响用户操作的 GUI 改动使用真实浏览器探索。审查可以同时查看结果、失败轨迹和状态图。
4. **先跑通一个 PR，再扩大。** 记录实际运行时间和定位成本，先在单次验收中确认失效能被看见。随后把稳定的快速项放进 CI，将需要模型、浏览器或更大状态空间的工作放进指定任务。发布触发可以先输出报告。保留当前的审批与发布授权。

### 各验证器的触发条件及通过依据

| 手段 | Diana 试点输入与不变量 | 证据和通过条件 |
| --- | --- | --- |
| 每次迁移的差分检查 | 同一份保存输入和两个隔离安装。先跑 #329 的历史错误作为负控，再比当前基线与迁移版。包含可测的有效零分及缺失、损坏、冲突输入。 | 已知回归产生具体字段差异，基线自比通过。迁移版和基线在所选案例的记录、错误、顺序、持久化状态和产物符合预先声明的比较规则。结论覆盖运行的案例。 |
| TLA+ / TLC | 现有 `DashboardService` 提交、取消、恢复与实际排空。用两个服务实例、一个结果目录和两个 `run_id` 建立小模型。分别检查每个结果目录至多一个 `JobManager` 租约，以及每个 `run_id` 至多一个未排空的作业。取消请求被接受与实际排空是不同状态。 | 保存模型配置和反例轨迹。提前释放占用的坏模型须产生反例。实现测试须包含不同 `run_id` 可以并行和同一 `run_id` 取消后、排空前拒绝再次提交。将实际事件对齐到模型转换，另外验证实现的占用和持久化。 |
| Lean | 首个纯逻辑选现有 `results.statistics.latest_samples` 的 attempt 选择。对合法记录序列证明各键唯一选出最后一条持久化记录，并明确输出键顺序。评分状态规范化另走 Python 比对。 | `lake build` 检查定理，检查证明依赖并拒绝 `sorry` 或未审查的额外假设。生成样例调 Lean 可执行参考程序与实际 Python 做差分。报告分别注明已证明规范和已测试 Python；需要证明生产代码时，另行验证实现与规范的连接。 |
| Bombadil | 启动实际 Core GUI 和 Diana provider，在隔离本地结果目录用批准的 CPU fixture 探索作业列表、详情、取消与重开。受控操作包括切换作业和重新载入。 | 每次记录必达页面、实际动作数、属性检查、trace 和截图。验证详情始终对应选中的 job ID，刷新后可从真实服务读取已持久化状态。达到探索时限但未触发目标动作记为未验证。发现违例用保存 trace 重放。 |

使用固定版本工具。TLC 的命令和有限常量放在模型配置旁，Lean 工具链跟项目一起声明，Bombadil 使用实际支持的 `bombadil browser test` 与 `--reproduce` 接口。工具环境、UI 选择器与作业事件观察点要在各自接入时用正例和负例证明可用。第一批快速 CI 复用 pytest 和标准库即可，先测可重复性与耗时再定运行预算。

## 5. 结构偏好及更新方式

建议以 `docs/development/structure.md` 作为 Diana 用户结构偏好的唯一入口，现有的验证文档和四个 Skill 的项目路由链接到它。包所在层级的 README 继续记录实际模块归属。上层 Skill 保存通用做法。用户修改偏好时更新同一份文件，并附一个代表性例子和实际影响。已经属于项目契约的规则另有可执行检查，并经相同 review 门槛更新。另一 Alpha 仓库实际采用这套结构偏好后，再把共同偏好移到既有 AlphaCore 共享 Skill 来源。Diana 保留自身特例和指向共同偏好的链接。

| 当前偏好 | 评审时怎么判断 |
| --- | --- |
| 文件树和文件名控制阅读熵 | 只看路径能否预测文件负责的行为？同层是否回答同一类问题？都要打开哪几处才能找到权威定义？用迁移前后相同的找代码任务比较首次命中、误开文件和跨包跳转。 |
| 一个行为有一个清楚的 owner | 在语义归属处检查依赖方向、现有调用、可见错误及测试位置。相同规则通过共同入口复用。协议兼容入口只为实际消费者保留，验证它调用同一个实现。 |
| 深度按调用者负担衡量 | 一级目录需要表达真实的归属。检查调用者要理解多少参数、规则和跳转，使用来自正常入口的测试验证。 |
| 与 Google 规范对齐 | Python 命名、导入和格式遵循相应官方章节。模块与包用描述性的 `lower_with_under`，类用 `CapWords`，内部实现按语境使用前导下划线。优先让调用处显式看出模块归属。按项目现有 formatter 与 lint 增量执行。Google 审查维度用于设计、正确性、复杂度、测试及一致性。文件树归属由 Alpha 的实际调用关系决定。 |

每个迁移 PR 附一行结构验收，例如“定位工作区数据库 schema、写入事务和实际消费者”。邀请未参与改动的同事或独立只读 reviewer 从路径开始寻找。将旧、新首次命中和错误跳转记录在同一张表，作为结构变好与否的证据。

## 6. 实施顺序、验收与回退

1. **验证器先行。** 在冻结的 main 上通过已有 `Artifacts`/analyzer 和 Core CLI 路径跑一份保存结果；以公开的工作区入口跑另一条读写路径。先证明基线自比通过、#329 可被识别、被改坏的下游产物即使分数相同也会失败。准备可重开的 SQLite fixture，并校验两边得到相同的初态。保存可重跑命令、预期、实际输出和失败日志。
2. **迁移 review 与其共享存储。** 记录结构前后和受影响调用方，校验已存在的数据库初开、事务回滚、关闭后重开、旧版 wheel 再打开新版写入的状态。如果依赖关系暴露了额外行为变更，把它拿回接口评审。以本地执行时间和误开文件数量决定能否扩大到其他目录。
3. **按风险补上工具接入。** 在独立的小改动里完成 TLC、Lean、Bombadil 的真实正负控和快速运行命令。触及相应契约时启用。先以 CPU、本地 fixture 与已保存输入验证形状和边界；存在真实模型或受保护资源需求时按既有授权跑对应端到端路径。
4. **每段审查后才推进。** 区分旧版已有失败与新差异。保留旧、新 wheel、输出目录和失败记录，结构提交保持可独立回退。如果实际调用方需要搬迁或 schema 改版，先确认方案及回退路径，再单独实施。第一轮通过后，用同样方法评估当前 main 上下一组最难定位的目录。

**进入第一轮实施的决定**是确认两个真实入口及其预期行为表。**判定第一轮完成的依据**是已知回归能被抓出，迁移后的实际双跑通过，公开 Core 加载和数据库重开通过，且盲找任务显示归属更容易定位。形式、差分和真实端到端各保留自己的结论。

## 参考依据

- [AlphaDiana-dev 实验基线](https://github.com/tmlr-group/AlphaDiana/tree/e4ff4dca1a751bac801e1f873f5b56464e02204f) · [#329 评分状态修复](https://github.com/tmlr-group/AlphaDiana/pull/329) · [#175 实验门禁](https://github.com/tmlr-group/AlphaDiana/issues/175) · [公开版的包归属](https://github.com/tmlr-group/AlphaDiana/blob/56908aeaf5ebd874b8000eb4842d6be83e7c867e/alphadiana/README.md)
- [Lauren Tan 演讲](https://ai.engineer/talks/O_zcc6Xl12g-all-code-is-slop-except-mine) · [pstack 实际入口验收](https://github.com/cursor/plugins/blob/main/pstack/skills/create-verification-skill/SKILL.md) · [Alive2 论文](https://pldi21.sigplan.org/details/pldi-2021-papers/5/Alive2-Bounded-Translation-Validation-for-LLVM)
- [TLC](https://lamport.azurewebsites.net/tla/tools.html) · [Lean 证明](https://lean-lang.org/theorem_proving_in_lean4/Propositions-and-Proofs/) · [Bombadil 浏览器命令](https://antithesishq.github.io/bombadil/browser/5.1.1-bombadil-browser-test.html)
- [Google Python 命名](https://google.github.io/styleguide/pyguide.html#s3.16-naming) · [Google Python 导入](https://google.github.io/styleguide/pyguide.html#s2.2-imports) · [Google 代码审查](https://google.github.io/eng-practices/review/reviewer/looking-for.html)
