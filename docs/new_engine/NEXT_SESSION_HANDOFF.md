# 下一会话交接：Auth Baseline Amendment 已完成；Issue #18 已关闭，下一入口 #19

> 快照日期：2026-08-29。
>
> 当前本地基线：`main` 已包含 Issue #18 的连接/认证实现提交、证据同步提交与本交接更新；Issue #18 的八项验收、双轴复审、GitHub 证据回填和关闭均已完成。
>
> 本文件是无会话记忆时的现行启动入口。它汇总继续工作必需的仓库状态、已完成边界、固定决策、未完成证据和启动顺序；不创造需求、合同或正式状态。冲突时按 `docs/19_documentation_governance.md` 回到对应权威来源。

## 1. 新会话先做什么

在仓库根目录依次执行：

```powershell
git status --short
git branch --show-current
git rev-parse HEAD
git rev-parse origin/main
git rev-list --left-right --count HEAD...origin/main
git log -8 --decorate --oneline
```

期望结果：

- 分支是 `main`。快照时工作树除本文件外应干净：Issue #18 的实现、测试与证据同步已提交。
- `HEAD` 必须至少包含 Issue #18 的实现提交 `79f91a6` 与随后的证据/交接提交，并保留 #17 的 `21449cf`、`ba80f9d`、`2e119d5`、`f615d08`、`ee2b023`、`7266fd8`、`b52da13`、`0858610`、`03340a8`、`e48694e`、`97d3eba`。出现 behind 或关键提交缺失时先审计提交来源。
- **权威仓库是 `tomatoj23/New_Mud_HY`**（`origin` 指向它，代码与 Issues 同属该仓库）。`tomatoj23/New_Mud_Codex` 是迁移前的旧仓库，已不再使用：不得向它推送代码，也不得在它上面创建、认领或关闭 Issue。使用 `gh issue` 时如未自动解析到 `New_Mud_HY`，显式带 `-R tomatoj23/New_Mud_HY`。
- **待办（需项目所有者裁决）**：Issues #1–#21 目前仍只存在于旧仓库 `New_Mud_Codex`，尚未迁移到 `New_Mud_HY`。因此本文件引用的 Issue 编号在权威仓库中暂时无法解析；在本条解决前，读取 Issue 内容可回查旧仓库，但任何写入操作都要先在 `New_Mud_HY` 建立对应票据。
- GitHub 原生子票 #11–#18 均已关闭。#19 声明阻塞于 #17/#18，#20 声明阻塞于 #19。
- 当前工作入口是 #19（`presence.enter` 与最小场景 snapshot）。父级 Slice 2 清单只追踪贡献与防止越界，不把 #20 验收并入 #19。

### 1.1 Presence WIP 的当前位置（重要）

Issue #17 时期工作树中的 `PresenceSnapshot`/`ResumeTicketCredential` 与 migration `0005` 仍未完成，属于 #19/#20 方向的 WIP。它们已不在工作树，而是保存在本地 git 引用中：

- 工作树改动与未跟踪文件在 stash：`presence-wip-before-remote-sync-20260829`（用 `git stash list` / `git stash show --include-untracked` 查看）。
- 同步前本地独有的提交 `009e737`（`chore: ignore .codebuddy and sync doc references to New_Mud_HY`）保留在分支 `backup/pre-sync-20260829`。

接手 #19/#20 时先恢复 WIP 并解决复审记录的一致性边界：ticket 重复保存 snapshot 的 AuthSession/GameAccount/Character/generation，但尚无跨行一致性数据库合同，必须决定增加约束/trigger 还是从 snapshot 派生。

### 1.2 本地环境

仓库不含 `.venv` 时按以下顺序重建（已验证可用）：

```powershell
python -m venv .venv                       # 全局 CPython 3.14.2
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e . --no-deps
```

`pip install -e .` 必需：`tests/test_contracts.py` 用子进程导入 `new_mud.settings`，未安装项目时该测试失败。

若本机 PATH 找不到全局 `gh`，使用 `artifacts\reports\gh-cli\expanded\bin\gh.exe`；先重新读取 Issues #19–#20 及评论，远端状态覆盖本快照。当前已验证环境是 Windows 10 `10.0.19045`、CPython `3.14.2`、PostgreSQL `18.4`、`requirements.lock` 精确依赖，以及 Playwright 使用系统 Edge（需设置 `PLAYWRIGHT_CHANNEL=msedge`，本机未下载 Chromium）。

## 2. 当前结论

### 2.1 已完成、当前缺口与 WIP

- 产品里程碑 M0 已 `complete`；`MILESTONE-001` 与 `ENGINE-001 / Engine Stage E0` 已 `verified`。
- Issue #9 / Engine Stage E1 / Slice 1 仍是当时注册、普通登录、refresh/logout、RecoveryCode 与 H5 single-flight 的已验证历史事实。
- Issue #10 已批准 `AUTH-005`：VerifiedContactMethod 与 VerificationChallenge 取代 RecoveryCode，当前渠道只启用 email。
- Issue #11 已把 V6、冻结合同、追踪、状态、差异、路线、tracer plan 和本交接统一到新认证权威。
- Issue #12 已交付 registration-verification REST、应用层 crypto/lookup、PostgreSQL 持久合并限流、加密 outbox 与独立 worker。
- Issue #13 已交付已验证邮箱最终注册与 H5：register 原子消费权威 challenge，创建 User、当前实例 GameAccount 和唯一 VerifiedContactMethod，保持零认证状态。
- Issue #14 已交付邮箱密码重置、即时认证撤销、安全通知 outbox 与 H5。
- Issue #15 已交付 RecoveryCode 不可逆退役与认证基线受控切换；旧 recover/rotate 统一返回 `410 RECOVERY_CODE_RETIRED`。
- Issue #16 已交付分层证据、SMTP opt-in 边界与正式双轴复审，完整记录见 `20_AUTH_BASELINE_EVIDENCE.md`。`AUTH-005=verified`。
- Issue #17 已交付版本化 Character 创建、名称策略、REST 与 H5 证据，`CHARACTER-001=implemented`。
- Issue #18 已交付运行时 `ConnectionSession`（仅内存，不为恢复建持久主表）、固定端点 `/ws/v1/game` 与 `session.authenticate`：只接受 access token，必须解析到仍 active 的 AuthSession/User/GameAccount，绑定不创建 Presence。协议层校验信封与 `seq`（每个连接从 1 严格递增），`session.authenticate` 只按连接本地幂等，新连接必须重新校验并重新绑定，撤销后的重放回库确认会话仍 active 而不返回旧成功。H5 只把脱敏摘要写入内存 store。
- #18 证据：WebSocket 协议测试 `14 passed`；串行 PostgreSQL 会话契约 `3 passed`；含 PostgreSQL 的全量后端 `332 passed / 1 SMTP skipped`；Ruff 与 format、mypy 91 source files、Django check、migration drift、Vue typecheck、Vitest 24、H5 build 通过；Playwright 三视口套件已执行，`desktop-chromium` 视口 `9/9` 通过（含连接/认证 E2E），`mobile-*` 视口不稳定——失败与 #18 无关，原因见 2.3。
- #18 双轴复审：两条被判为「致命语法错误」的 finding 经核实为误报——`except A, B, C:` 是 Python 3.14 的 PEP 758 合法语法，仓库既有代码同形且全部测试通过。已修复的 hard findings 为：端点路径改为契约冻结的 `/ws/v1/game`（无尾斜杠）、重放前回库确认 AuthSession 仍 active、客户端同连接重试复用 request id、序号缺口即关闭连接重建、跨实例 token 返回 `TOKEN_INVALID`。判定为非阻塞的 judgement 已按建议处理：删除死代码集合与无消费方的 `ping()`/`stale`，提取 `payload_invalid` 消除重复。
- 复审期间发现一条测试卫生约束：**不要在 `async def` 测试上使用 `override_settings`**。它在本仓库的 async 上下文中无法可靠恢复，`CONTENT_INSTANCE_ID` 与 token TTL 会污染后续测试（曾造成 91 failed / 134 errors）。改为直接构造过期 claims 或更新 GameAccount 字段。
- 未完成：#19 `presence.enter`/最小 snapshot、#20 `session.resume`/`presence.recover`、Slice 3 takeover；Presence WIP 仍停在 stash（见 1.1）。

### 2.3 已知缺陷：Playwright 三视口 E2E 不稳定（发现于 #18，但不由 #18 引入）

本缺陷在 Issue #18 收尾阶段的三视口验证中暴露；归因显示它不是 #18 引入的回归，因此 #18 维持关闭，由 GitHub Issue #21 独立跟踪（#21 正文已注明发现来源）。注意 #21 与 #18 一样创建在旧仓库 `New_Mud_Codex`（见第 1 节），迁移后需按新编号对齐。

**现象**：同一套 E2E 连续运行，失败数随运行次数递增且不能稳定复现——污染库上依次为 `2 failed` → `13 failed`，换用干净库后为 `13 passed / 6 failed / 8 skipped`。单独运行任一 spec 或任一视口都能通过。桌面视口始终全绿，失败集中在 `mobile-modern-high-dpi` 与 `mobile-ultrawide-landscape`。

**主因：安全通知 heartbeat 没有常驻 worker 刷新。** `authentication_baseline_operations.py` 的 `require_authentication_baseline_operational()` 要求 `verification_delivery_heartbeat_at` 与 `security_notification_heartbeat_at` **两个** heartbeat 都在 `AUTH_VERIFICATION_HEARTBEAT_MAX_AGE_SECONDS` 内 fresh，否则注册/重置返回 `503 VERIFICATION_SERVICE_UNAVAILABLE`。Playwright 的 webServer 只启动 Django `runserver`，从不常驻 `process_security_notifications --watch`，因此第二个 heartbeat 必然随运行时长过期——这解释了「跑得越久失败越多」。

**加重因素：E2E 数据库从不重置。** `scripts/run_playwright_backend.py` 只执行 `migrate`，不重置数据。实测 `new_mud` 库已累积 `1256` 个 `VerificationRateLimitBucket` 行与 `230` 个测试 GameAccount。所有测试共享同一 IP 限流维度，计数累加使 `retry_after` 偏离 60，直接击穿 `auth-flow.spec.ts:109` 的 `toEqual({ status: "accepted", retry_after: 60 })`；换干净库后失败由 13 降到 6，验证了该因素。

**归因证据**：干净库上 6 个失败里 **4 个是 `auth-flow.spec.ts` 的既有测试**（#17 时期编写，#18 未改动），说明失败不来自本票改动。

**修复方向**：让 E2E 后端常驻两个 heartbeat worker（或在测试环境显式刷新 security-notification heartbeat），并在每次运行前重置数据库（`flush` 或使用独立库名，例如本次验证用的 `new_mud_e2e_clean`）。已开 GitHub Issue #21 跟踪，并列入下方 Issue 索引（同样位于旧仓库，迁移后需重新建立）。

**当前约定**：#18 及后续票据的 E2E 证据以 `desktop-chromium` 视口为准；三视口套件在缺陷修复前不作为关闭门禁。

### 2.2 Issue 索引

| Issue | 状态/职责 | 阻塞 |
| --- | --- | --- |
| #9 | 已关闭；E1 / Slice 1 历史证据 | — |
| #10 | 已关闭 Spec；已验证联系方式注册与账号恢复基线修订 | — |
| #11 | 权威修订；V6/合同/追踪/状态/计划/交接 | 无 |
| #12 | 已关闭；challenge、crypto、持久限流、outbox 与 worker 投递 tracer | #11 |
| #13 | 已关闭；已验证邮箱最终注册与 H5 | #12 |
| #14 | 已关闭；邮箱密码重置、即时认证撤销、安全通知与 H5 | #13 |
| #15 | 已关闭；RecoveryCode 退役与认证基线原子切换 | #14 |
| #16 | 已关闭；分层证据、SMTP opt-in 边界与正式双轴复审 | #15 |
| #17 | 已关闭；版本化 Character 创建 | 无 |
| #18 | CLOSED；ConnectionSession 与 `session.authenticate` | 无 |
| #19 | OPEN；`presence.enter` 与最小场景 snapshot | #17、#18 |
| #20 | OPEN；`session.resume` 与 `presence.recover` | #19 |
| #21 | OPEN；修复 Playwright 三视口 E2E 的认证运行态 heartbeat 与数据库重置 | 无 |

## 3. 不得混用的状态

| 命名空间/记录 | 当前值 | 准确含义 |
| --- | --- | --- |
| 产品里程碑 M0 | `complete` | V6 的 M0 产品结果已完成 |
| `MILESTONE-001` | `verified` | 有证据证明 M0 已 complete |
| `ENGINE-001` / E0 | `verified` | Engine Stage E0 实现与验收已关闭 |
| `AUTH-001`、`AUTH-002` | `verified` | Issue #9 的注册零隐式登录和会话生命周期历史证据仍成立 |
| `AUTH-004` | `retired` | RecoveryCode + PresenceRecovery 的旧复合追踪项已拆开，ID 不复用 |
| `IDENTITY-001` | `verified` | 每实例一个 User 永久映射一个 GameAccount 已由 Issue #9 验证 |
| `AUTH-005` | `verified` | Issues #11–#16 已交付权威、运行实现、分层验证和无未解决 hard finding 的正式双轴复审 |
| `AUTH-003` | `specified` | #18 已交付连接与认证；active/grace PresenceSnapshot 租约、并发 enter 与 takeover 证据仍在 #19 及 Slice 3 |
| `AUTH-006` | `specified` | PresenceRecovery 属于 #20，takeover 仍独立 |
| `CHARACTER-001` | `implemented` | #17 已验证 Character 创建；GM 审计、账号退休和发布级关闭恢复证据仍缺，不得提前宣称 verified |
| `CLIENT-001`、`NFR-001`、`NFR-002` | `blocked` | 完整浏览器、容量/soak 与发布级恢复证据未完成 |
| `RELEASE-001` / PublicV1Gate | `blocked` | 尚不具备公开接纳真实玩家的发布证据 |

追踪状态使用 `specified / implemented / verified / blocked / retired`；产品里程碑状态使用 `not_started / in_progress / blocked / complete`。不要把产品 M0 写成 verified，也不要把 `MILESTONE-001` 写成 complete。

## 4. 已冻结、不要重新解释的认证决策

- 登录仍只使用账号名和密码；邮箱、未来手机号不是登录名、passwordless 或 MFA。
- 新注册必须先验证 email，最终事务创建 User、当前实例 GameAccount 与 VerifiedContactMethod，但创建零 AuthSession/token/Character/Presence。
- password reset 只使用 purpose 隔离的短期 VerificationChallenge，成功后撤销 User 跨实例全部 AuthSession/family/credential，不改变 GameAccount lifecycle，也不自动登录。
- RecoveryCode 已停止签发、展示与消费，旧 recover/rotate 统一返回 `410 RECOVERY_CODE_RETIRED`；兼容路由仍须在 Public V1 前删除。
- 完整联系方式只保存应用层密文；精确查询和唯一性只使用独立 keyed lookup digest；Django `User.email` 保持为空。
- HTTP 不同步发送 SMTP。两个 worker 以 `--watch` 长驻并刷新 heartbeat；全局故障打开共享 circuit，单消息失败只重试/终结对应任务。
- 格式有效的 request 返回非枚举 202；request 需要 `Idempotency-Key`，限流状态持久化到 PostgreSQL。
- 每个受保护 HTTP/WebSocket 入口必须把 access token 解析到仍 active 的 AuthSession；JWT 剩余寿命不能绕过撤销。WebSocket 只接受 access token，refresh token 不进入 WebSocket payload。
- 默认自动测试使用 fake/locmem 邮件适配器且零公网。163 SMTP 只用于显式 opt-in 的开发 smoke；秘密只从 Git 忽略的本地环境文件或部署 secret manager 注入。

## 5. 历史边界

- Issue #9、`AUTH-001/002` 与 E1 / Slice 1 的 134 项真库 pytest、静态门禁和 H5 E2E 证据不被倒写。
- 历史文本中的“独立登录”和 RecoveryCode 描述只说明当时交付，不是当前产品文案或后续实现授权。
- ADR-0004 已由 ADR-0005 取代其中 RecoveryCode 决策；其“不自动恢复 Presence”以及 PresenceRecovery 与显式 takeover 分离的边界继续成立。
- `requirements_v5.md`、归档 handoff 与旧工作日志保持只读历史，不回写新决策。

## 6. Issue #18 收尾边界

- SMS provider、手机号国家规则、短信模板报备、成本、consent 与发送限制。
- 邮箱/手机号作为登录名、passwordless、MFA 或微信登录。
- 联系方式管理页面、自助换绑、24 小时 replacement worker。
- 账号关闭、重新启用、永久退休任务与公开端点。
- #18 只交付连接建立与 `session.authenticate`。`presence.enter`/snapshot 属于 #19，resume/recover 属于 #20，跨 AuthSession takeover 属于 Slice 3；#18 对这些请求返回 `REQUEST_TYPE_UNSUPPORTED`，不伪造行为。
- Presence WIP 保留在 stash（见 1.1），未进入任何 #18 提交。
- CAPTCHA provider、完整发布浏览器矩阵、容量/soak 或 PublicV1Gate 完成声明。

## 7. 下一步

1. 复核工作树只含本次 #18 提交，并按 1.1 确认 Presence WIP 仍可从 stash 与备份分支恢复。
2. 读取 Issue #19 正文/评论和实时 blocker/assignee，按 issue tracker 约定认领后使用 `/implement #19`。
3. #20 等 #19；每张票只按自身验收推进，父级 Slice 2 仅在 #17–#20 的共同证据齐备后提升。

## 8. 权威来源

| 问题 | 来源 |
| --- | --- |
| 产品结果、范围、里程碑 | `requirements_v6.md` |
| 领域名称和定义 | `CONTEXT.md` |
| 长期认证决策 | `docs/adr/0005-0008` |
| API、状态机、H5、运维测试机制 | `docs/new_engine/08`、`13`、`15`、`16` |
| WebSocket 协议目录 | `docs/new_engine/11_PROTOCOL_CATALOG.md` |
| 运行时会话分层 | `docs/new_engine/03_RUNTIME_SESSIONS.md` |
| 需求证据成熟度 | `docs/new_engine/17_REQUIREMENTS_TRACEABILITY.md` |
| 当前实现与验证结果 | `docs/new_engine/18_IMPLEMENTATION_STATUS.md` 第 3.11 节 |
| 实施顺序 | `docs/new_engine/10_ROADMAP.md`、`plans/m0-e1-tracer-bullets.md` |
| 最近完成 ticket | GitHub Issue #18 |
| 当前实施入口 | GitHub Issue #19；父级追踪见 `plans/m0-e1-tracer-bullets.md` 的 Character Slice 2 |
| 后续 Slice 2 票据 | GitHub Issues #19、#20，按各自 `Blocked by` 推进 |

## 9. 工程与证据边界

- 保留来源不明的已有修改，不执行破坏性还原或清理。
- `evennia-main/` 和 XKX100 来源目录只作为参考/输入，不改写。
- 邮箱授权码、PostgreSQL 凭据及所有密钥不进入仓库、Issue、命令参数、日志、fixture 或合同制品。
- PostgreSQL 测试与全量 pytest 严格串行，避免数据库和临时目录竞争。
- 结构检查、局部测试、内部候选或 163 smoke 都不能提升 PublicV1Gate。
- 现行事实只更新本入口、17/18、计划或对应权威文档；归档只用于历史追溯。
- 当前本地 #18 提交尚未 push；本次关闭授权不包含 push，只有用户另行明确授权后才推送。
