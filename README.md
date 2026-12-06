# 🐋 Watch the Spire

**《杀戮尖塔 2》数据监控台** —— 实时记录每层地图与路线、逐场战斗明细、
局后总结与全局统计，全部在一个本地网页里看。

---

> ## ⚠️ 一些注意事项
>
> **本项目由AI制作。若您无法接受AI项目，请不要下载。后续可能还会使用agent进行更新及维护，可能包括README和Changelog的编写。**
> 
> **本项目目前仅支持简体中文。Simplified Chinese only currently. Translations for other languages are in further updates.**
> 
> **该项目目前正处于测试阶段。由于我无法保证deepseek的编写质量以及我的能力问题，本项目可能会有很多的bug甚至危害您的电脑，请考虑再三后下载，并积极发送反馈和建议，这对我的开发非常重要。**
---

## 亮点

- **零第三方依赖** —— 只用 Python 标准库（`http.server` / `sqlite3` / `dataclasses` / `struct`）。
  没有 `pip install`，没有前端构建，克隆下来就能跑。
- **实时采集** —— 轮询游戏写出的状态文件，变化即 diff 成事件流。
  开局就能监测（不必等到第一场战斗结束）。
- **单人 / 多人** —— 多人局按玩家分流，每人一套评分与事件回放，并带排行榜。
- **从游戏文件提取数据** —— 卡牌/遗物文案与数值直接从 `.pck` 本地化表与
  .NET 程序集里解析出来（纯 Python 实现的元数据与 IL 解析，不依赖 dnSpy 之类工具）。
- **中文名不依赖 mod** —— 名称库同样从游戏本体的本地化表提取（2606 个 ID），
  所以敌人/卡牌/遗物/事件都能显示官方中文名，不需要装 DanmakuSpire。
- **黑箱对局模拟器** —— 不需要启动游戏就能跑端到端回归。

## 环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Windows（游戏本体目前只有 Windows 版） |
| Python | 3.10 或更高 |
| 依赖 mod | [DamageMeter](https://steamcommunity.com/sharedfiles/filedetails/?id=3747557283)（用于采集战斗数据）|

## 快速开始

```bat
git clone https://github.com/Litru0111/watch-the-spire.git
cd watch-the-spire

REM 0) 环境自检 —— 会逐项告诉你数据源/游戏目录是否就绪
sts2mon.cmd doctor

REM 1) 从游戏文件提取名称库/文案/数值（只需一次，实测约 10 秒）
REM    名称库来自游戏本体的本地化表，所以中文名**不需要装任何 mod**
sts2mon.cmd extract

REM 2) 导入历史对局
sts2mon.cmd ingest

REM 3) 打开仪表盘
sts2mon.cmd serve
REM   → http://127.0.0.1:8770
```

实时监控（玩游戏时开着它）：

```bat
sts2mon.cmd watch
```

### 静默启动（不弹黑框）

上面两条命令都会占住一个命令行窗口。想双击就开、并且任务栏里干干净净，
用仓库里的 `launcher\open-spire.ps1` —— 它用 `pythonw.exe` 起进程（GUI 子系统，
根本不分配控制台），先跑一遍 `ingest` 再起 `watch`，然后把浏览器打开。

做法：右键 → **新建快捷方式** → 对象位置填（把路径换成你的）：

```
powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\watch-the-spire\launcher\open-spire.ps1"
```

右键快捷方式 → 属性 → **更改图标**，选 `launcher\spire.ico`。

参数：

| 参数 | 作用 |
|---|---|
| `-Port 8771` | 换端口（默认 8770）。开第二个实例、或者端口被占用时用 |
| `-NoOpen` | 只起服务，不自动打开浏览器 |
| `-ShowLog` | 直接打开最新的监控日志 |

几个要点：

- **不用 PATH 里的 `pythonw.exe`**。`WindowsApps` 下那个是「应用执行别名」，
  它自己会再拉起一个真实进程，结果常驻父子两个、杀的时候还得先父后子。
  脚本先用 `python.exe` 问出真实解释器（`sys.executable`），再从同目录取
  `pythonw.exe`。
- **pythonw 没有控制台，所以什么都写进日志**：`.sts2mon\logs\` 下的
  `launcher-<端口>.log`（启动过程）、`watch-<端口>.log` + `.err.log`（服务本身）、
  `ingest-<端口>.log` + `.err.log`（导入）。启动失败时会弹窗提示，并把
  `watch` 的报错尾部一起显示出来。
- **端口已经在跑就直接开页面**，不会重复起进程（实测热启动 0.5 秒）。
- 脚本自己找项目根（脚本目录 / 上一级 / 上一级的子目录 / 再往上），
  所以整个目录搬走、或者仓库多套了一层目录，都不用改脚本。
- 脚本文件是 **UTF-8 带 BOM** 的，别用会掉 BOM 的编辑器另存 ——
  PowerShell 5.1 读无 BOM 的 UTF-8 会按 ANSI 解析，中文全变乱码。

### 不用 .cmd 启动器

`sts2mon.cmd` 会自动设好 `PYTHONPATH`，所以**从任何目录**调用都可以。
如果直接走模块方式，则必须在**项目根目录**下执行：

```bat
cd watch-the-spire
python -m sts2mon doctor
```

或者安装成命令（会写进当前 Python 环境）：

```bat
pip install -e .
watch-the-spire doctor
```

## 它监控什么

| 页面 | 内容 |
|---|---|
| **全局统计** | 角色胜率、进阶分布、死亡原因；附「进度/卡牌」两个子页（逐层遭遇、抓牌倾向） |
| **对局记录** | 左：对局列表（可切全部/单人/多人；**无效对局不显示**，标题下方注明「另有 N 场因含有 X 被剔除」）；中：地图与路线、玩家排行榜；右：逐层数据、局后总结（评分+路线+数值曲线）、单场战斗明细 |
| **实时监控** | 当前层数/房间、敌我 HP 与出牌、卡牌抓取监控、事件与选择、我方数值预测 |

## 数据从哪来

全部是**只读**采集，程序不会改写任何游戏文件。

| 数据源 | 提供什么 | 位置 |
|---|---|---|
| `current_run.save` | 权威 HP/金币/牌组、地图路线、选择记录 | `<游戏数据>/steam/<id>/modded/profile*/saves/` |
| `DamageMeter_combat_state.json` | 战斗内逐回合/逐卡数据 | `<游戏数据>/DamageMeter_combat_state.json` |
| `skada_run_token.json` | 「新一局」的第一信号 | 同上目录 |
| `rdps_meter/<seed>.json` | 更细的逐卡伤害/增益 | 同上目录 |
| `history/*.run` | 对局结束后落盘的完整存档 | `<游戏数据>/steam/<id>/modded/profile*/saves/history/` |
| `name_library.json` | 中文名称库（`extract` 从游戏 `.pck` 提取，3900+ 个 ID） | `.sts2mon/`（本程序自己的数据目录） |
| `object-catalog.json` | 装了 DanmakuSpire 时并入，**不再必需** | `<游戏数据>/DanmakuSpire/` |
| `logs/godot*.log` | 出牌日志，以及**本局加载了哪些 mod** | `<游戏数据>/logs/` |

`<游戏数据>` 在 Windows 上是 `%APPDATA%\SlayTheSpire2`。

### 哪些对局不进列表

对局列表只显示「真的能拿来比较」的对局。库里仍留着原始记录（一条都不删），
只是打上 `source` 标记后不再出现在列表里：

| `source` | 什么情况 | 判定依据 |
|---|---|---|
| `run_history` | 正常对局 | 游戏落盘的 `.run` |
| `replay` | 回放残留（`demo` 重放出来的假对局） | `end_time - start_time` 与 `run_time` 差几十秒 |
| `live-aborted` | 开局就退 / 回主菜单时落下的空局 | 无结局且时长极短 |
| `mod-forbidden` | **用了会改写卡牌/怪物的 mod** | 见下（日志 + 牌库两条判据） |

`mod-forbidden` 目前涵盖 **东尼算法（AutoAnthony）** 与 **怪物东尼（MonsterAnthony）**：
它们每局随机重写卡牌效果或怪物数值，那种对局的伤害、胜率跟正常对局没有可比性。

判定方式（一）：`.run` 存档里**没有** mod 列表（这一点实测确认过），所以只能读游戏日志 ——
真正被加载的 mod 会留下 `[ModLaunchManager] loading <id> in the game's context`，
被禁用的 mod 只有 `Skipping loading mod <id>` 与 `Found mod manifest file`，
两者必须区分，否则会把「装了但关掉」的 mod 算进来。日志按会话切分
（`godot.log` 是当前会话，`godot<时间>.log` 是上一次会话的收尾），
把对局的 `start_time` 落进对应窗口即可得到「这局加载了什么」。

名单可以自己改：在数据目录放 `forbidden_mods.json`，形如
`{"某某Mod": "某某mod"}`（键是 mod 的 id，值只用于界面提示）。
日志被清掉的历史对局**一律保留** —— 宁可放过，也不误杀。
`sts2mon doctor` 的最后几行会直接告诉你「本局会话加载了 N 个 mod」以及是否命中。

**第二条判据：牌组里有牌库中不存在的卡。** 这条不看日志，只看数据本身 ——
对局牌组里出现了游戏牌库里根本没有的卡（例如东尼算法生成的 `CHAOS_SILENT_CARD012`），
那就只可能是有 mod 在开局时改写/生成过卡牌。阈值是「至少 2 张，且占牌组 20% 以上」：
牌库本身有缺口（`SCARE` 这张牌在 `.pck` 里没有译名，正常对局会偶然命中 1 张），
而真被改写的对局是 22/24、18/32，两者区间差得很远。
好处是**历史对局也判得了**（不依赖还留着的日志）；代价是对「只改怪物不改卡牌」的
mod 无效，所以两条判据并列保留，任一命中都不进列表。

列表标题（「对局列表 N 场」）下面会多一行说明，例如
`另有 2 场因含有 东尼算法、怪物东尼 被剔除`，鼠标停上去能看到具体是哪几场
（`NFBDD9TN5YP6`、`QAL1BWSET732`）。这个数来自 `/api/runs` 的 `summary` 字段
（`mod_excluded` / `mod_names` / `mod_run_ids`），**不跟着单人/多人筛选变化** ——
被剔除的对局本来就不在任何筛选结果里，跟着变反而看不懂。

### 能力边界（不掩饰）

- 对局存档**离开该层才写入**，所以实时数据有一层延迟；战斗内数据来自 DamageMeter。
- `.run` 里**没有**「本机是谁」的字段，只能靠存档路径里的 Steam ID 推断。
- **无法检测是否用过 SL（读档）** —— 游戏不留下任何痕迹。
- **mod 检测有两条判据，各有盲区**：日志判据只能覆盖「还有日志的时段」，
  但连「只改怪物不改卡牌」的 mod 也抓得到；牌库判据覆盖全部历史，
  但只对「卡牌被改写」有效。两条都不命中 ≠ 一定没用 mod（例如只改事件的 mod）。
- **中文名不依赖 mod**：由 `extract` 从游戏本体的本地化表提取成名称库；
  没跑过 `extract` 且没装 DanmakuSpire 时，才会退化成英文 ID。
  少数**未实装/隐藏内容**在游戏里没有译文，这类 ID 会缺名（属正常，不是提取 bug）。

## 配置

两个环境变量，路径解析的优先级都高于自动探测：

| 变量 | 作用 | 默认 |
|---|---|---|
| `STS2MON_DATA` | 数据目录（数据库、提取结果） | `<项目根>/.sts2mon` |
| `STS2MON_GAME` | 游戏安装目录 | 自动探测（Steam 库文件 + 常见路径） |

例：

```bat
set STS2MON_DATA=D:\my-sts2-data
set STS2MON_GAME=D:\SteamLibrary\steamapps\common\Slay the Spire 2
sts2mon.cmd doctor
```

## 命令一览

| 命令 | 说明 |
|---|---|
| `doctor` | 环境自检：路径解析结果、各数据源是否就绪 |
| `extract` | 从游戏文件提取名称库/文案/数值（公开版不含这些数据） |
| `ingest` | 导入全部历史对局 |
| `serve` | 启动仪表盘（`--watch` 同时开监控） |
| `watch` | 实时监控 + 仪表盘 |
| `demo` | 把一场真实对局重放成实时数据流（不用启动游戏） |
| `stats` | 命令行打印全局统计 |
| `export` | 导出统计结果（CSV/JSON） |
| `clean` | 清理 `live-*` 实时残片 |

## 自检与回归

```bat
python tools\selftest.py                 # 端到端
python tools\selftest_validity.py        # 无效对局（回放残留 / 空局 / 含禁用 mod）的识别与隐藏，45 项
python tools\simulate_runs.py --runs 25  # 黑箱模拟器（不需要游戏）
python tools\verify_sim_kills.py         # 验证模拟器「真能抓到 bug」（注入历史 bug 看是否报错）
```

部分测试需要真实存档或提取数据才能跑（会在输出里标明跳过原因，不会假装通过）。
详见 [docs/测试说明.md](docs/测试说明.md)。

## 架构

```
适配器 Adapter ──► 事件总线 EventBus ──► 状态机 Tracker ──► 存储 Store(SQLite)
                                                              │
                                              分析 Analytics ──┴──► 仪表盘 Dashboard
```

实时、回放、历史三条路径**共用**同一套 Tracker 与 Store，
所以「实时看到的」和「事后复盘的」保证一致。

### 关键文件

| 文件 | 职责 |
|---|---|
| `sts2mon/paths.py` | 数据目录与游戏目录解析（环境变量 > 项目根 > 用户目录） |
| `sts2mon/adapters/` | 各数据源适配器（存档 / 战斗 / 令牌 / rdps / 历史） |
| `sts2mon/tracker.py` | 事件流 → 对局状态的状态机（含多人分流） |
| `sts2mon/model.py` | 数据模型 + SQLite 持久化（含自愈式列迁移） |
| `sts2mon/summary.py` | 局后总结与评分 |
| `sts2mon/mods.py` | 从游戏日志判定每局加载了哪些 mod（排除改写卡牌/怪物的对局） |
| `sts2mon/glossary.py` | `game_card_ids()`：游戏牌库的静态卡牌清单（牌库判据用） |
| `sts2mon/effects.py` | 卡牌/遗物文案与数值（含升级增量） |
| `sts2mon/web.py` | HTTP 服务与 JSON 接口 |
| `sts2mon/assets/dashboard.html` | 整个前端（单文件，无构建步骤） |
| `tools/extract_names.py` | 从 `.pck` 提取**名称库**（不依赖任何 mod） |
| `tools/extract_*.py` | 从 `.pck` / `.dll` 提取文案与数值 |
| `tools/simulate_runs.py` | 黑箱对局模拟器 |
| `launcher/open-spire.ps1` | 静默启动器（`pythonw` + 日志重定向），桌面快捷方式指向它 |

更多设计说明见 [docs/](docs/)。

## 许可

[MIT](LICENSE)。游戏相关的商标与内容归其各自权利人所有。
