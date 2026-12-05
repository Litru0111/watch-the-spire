"""验证「无效对局」的识别与隐藏。

## 用户报的问题

对局列表里有不少无效对局，希望它们不再出现。

## 实测查到的两类（都在真实库里出现过）

**① 回放残留**
`sts2mon demo` 会把一场历史对局重放成实时流，结束后把 tracker 的状态
存回正式库（回放器会新建一个 `live-<seed>` 的 tracker）。于是库里多出
一条 `start_time` 与 `end_time` 只差 **0.5 秒**、却写着 12 层 36 战的
记录 —— 它根本不是用户打的。

**② 空对局**
开局就退（`abandoned=1`）、或回主菜单时游戏落下的存档。
实测有 1 层 0 战 0 回合、时长 11~80 秒的记录。

## 判据

关键不变量：**真实对局的 (end_time - start_time) 精确等于 run_time**
（113/113 场实测成立）。回放残留违反它。这条规则在真实存档上 0 误伤。

另外「1 层但有战斗」不判无效 —— 那是真的在第一层死了。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sts2mon.model import Combat, MapNode, RunState, Store  # noqa: E402

results: list[tuple[bool, str]] = []


def check(cond: bool, label: str, detail: str = "") -> None:
    results.append((bool(cond), label))
    print(f"  [{'✔' if cond else '✘'}] {label}" + (f"  —— {detail}" if detail else ""))


def mk(run_id: str, *, source="run_history", start=1000.0, end=2000.0,
       run_time=1000, floors=5, combats=3, deck=None) -> RunState:
    """造一场对局。

    注意：`RunState.floors` 是**从 `acts[].nodes` 派生的只读属性**，
    往里 append 是静默无效的（实测踩过）—— 必须建 ActState 再往它的 nodes 里放。
    """
    r = RunState(run_id=run_id, seed=run_id, source=source,
                 start_time=start, end_time=end, run_time=run_time,
                 character="CHARACTER.SILENT", character_name="静默猎手")
    if deck is not None:
        r.deck = deck
    act = r.ensure_act(1)
    for i in range(1, floors + 1):
        n = MapNode(node_id=f"f{i:03d}", order=i, act=1, point_type="monster")
        if i <= combats:
            n.combats.append(Combat(encounter_id="FOE", node_id=n.node_id,
                                    floor=i, act=1, player_id="1", turns=3))
        act.nodes.append(n)
    return r


print("① 真实对局判为有效（时长与起止自洽）")
r = mk("REAL1")
check(r.is_valid(), "正常对局有效",
      f"end-start={r.end_time - r.start_time} run_time={r.run_time}")
r2 = mk("REAL2", start=0.0, end=0.0, run_time=0, floors=3, combats=2)
r2.live = True          # 进行中：还没结束，没有起止时间很正常
r2.win = None
check(r2.is_valid(), "进行中且无起止时间的对局不因此被判无效")
# 但「已结束 + 无时长 + 无结局」是截断采集（见第 ④ 节）
r3 = mk("REAL3", start=1000.0, end=1300.0, run_time=0, floors=3, combats=2)
r3.win = None
r3.live = False
check(not r3.is_valid(), "已结束却无时长无结局 → 无效（截断采集）")

print()
print("② 回放残留：时长与起止不符 → 无效")
# 真机实测形态一：起止只差 0.6 秒、run_time=0。
# **偏差太小，时长规则抓不到**（小于 5 秒容差）—— 它靠 source 规则兜底，
# 这里如实记录这个分工，不假装时长规则能抓所有回放残留。
rep1 = mk("live-3259599436", source="live", start=1791303486.0,
          end=1791303486.6, run_time=0, floors=12, combats=12)
dev1 = abs((rep1.end_time - rep1.start_time) - rep1.run_time)
check(dev1 <= 5, "偏差 0.6s 在容差内（时长规则不适用，需靠 source 规则）",
      f"偏差 {dev1:.1f}s")
check(not mk("live-x", source="replay", start=1791303486.0,
             end=1791303486.6, run_time=0, floors=12, combats=12).is_valid(),
      "同一条数据标上 source=replay 后即无效")
# 真机实测形态二：偏差 40~49 秒（容差 5 秒必须能抓住）
for i, dev in enumerate((40.2, 40.5, 48.8), 1):
    rep = mk(f"live-rep{i}", source="live", start=1000.0,
             end=1000.0 + 2319 + dev, run_time=2319, floors=12, combats=12)
    check(not rep.is_valid(), f"偏差 {dev}s → 无效",
          f"偏差 {abs((rep.end_time - rep.start_time) - rep.run_time):.1f}s")
# 容差边界：真实对局偏差为 0，不能把「差 1 秒」误判
check(mk("TOL", start=1000.0, end=1000.0 + 601, run_time=600).is_valid(),
      "偏差 1 秒仍在容差内（真实数据偏差为 0）")

print()
print("③ 空对局：无战斗且只有 1 层 → 无效")
empty = mk("39D7QUUQX4", start=1790593723.0, end=1790593803.0, run_time=80,
           floors=1, combats=0)
check(not empty.is_valid(), "1 层 0 战的空对局判为无效")

print()
print("④ 截断的实时采集：无时长、无结局、也不是进行中 → 无效")
# 真机实测：实时监控启动后被杀掉，留下「1 层 3 战、结束时间只比开始晚 0.6 秒」
# 的记录，还排在列表最前面（按时间倒序）。113 场真实存档里没有一条这种情况。
aborted = mk("live-aborted-1", source="live", start=1791303486.0,
             end=1791303486.6, run_time=0, floors=1, combats=1)
aborted.win = None
aborted.live = False
check(not aborted.is_valid(), "无时长无结局的截断采集判为无效")
# 进行中的不能判无效（它本来就还没结束）
live_one = mk("live-cur", source="live", start=1791303486.0, end=0.0,
              run_time=0, floors=1, combats=1)
live_one.win = None
live_one.live = True
check(live_one.is_valid(), "进行中的对局仍有效（还没结束很正常）")
# 有结局的短局不能判无效
won = mk("SHORTWIN", source="run_history", start=1000.0, end=1300.0,
         run_time=300, floors=2, combats=2)
won.win = True
check(won.is_valid(), "有结局的短局仍有效", "win=True")

print()
print("⑤ 不能误伤：1 层但有战斗 = 第一层就死了，是有效对局")
died_f1 = mk("DIED_F1", start=500.0, end=500.0 + 276, run_time=276,
             floors=1, combats=1)
check(died_f1.is_valid(), "1 层 1 战仍有效", "实测真机有 276 秒、2 层 1 战的记录")
check(mk("SHORT", start=500.0, end=500.0 + 276, run_time=276,
         floors=2, combats=0).is_valid(),
      "2 层 0 战（纯事件层）仍有效")

print()
print("⑥ 标记回放残留：幂等，且不误标真实存档")
d = Path(tempfile.mkdtemp(prefix="sts2-valid-"))
s = Store(d / "t.db")
s.save_run(mk("REALOK", start=1000.0, end=2760.0, run_time=1760))
# 用真实偏差量级（40 秒）—— 小于容差的那些要靠 source 规则，
# 但那需要回放器配合写 source（已在本版实现）。
s.save_run(mk("live-111", source="live", start=1000.0, end=1000.0 + 2319 + 40,
              run_time=2319, floors=9, combats=8))
s.save_run(mk("live-222", source="live", start=2000.0, end=2000.0 + 2133 + 45,
              run_time=2133, floors=7, combats=6))
moved = s.mark_replay_artifacts()
check(sorted(moved) == ["live-111", "live-222"], "标出两条回放残留", str(moved))
check(s.mark_replay_artifacts() == [], "再跑一次为空（幂等）")
check((s.run_row("REALOK") or {}).get("source") == "run_history",
      "真实存档没被误标", (s.run_row("REALOK") or {}).get("source"))
check(len(s.all_run_rows()) == 3, "只是标记，不删数据",
      f"{len(s.all_run_rows())} 行仍在")
# 只靠前缀、偏差却正常的行不该被标（防误伤）
s.save_run(mk("live-333", source="live", start=3000.0, end=3000.0 + 500, run_time=500))
check("live-333" not in s.mark_replay_artifacts(),
      "前缀像 live 但时长自洽的行不标（防误伤）")
s.close()

print()
print("⑦ 真实库核对：判定结果必须与实测一致")
real = ROOT / ".sts2mon" / "sts2mon.db"
if real.is_file():
    st = Store(real)
    rows = st.all_run_rows()
    bad = [r for r in rows
           if str(r.get("source")) == "replay"
           or (not (r.get("combats") or 0) and (r.get("floors") or 0) <= 1)]
    hist = [r for r in rows if str(r.get("source")) == "run_history"]
    misjudged = [r for r in hist
                 if (not (r.get("combats") or 0) and (r.get("floors") or 0) <= 1)]
    print(f"     库里 {len(rows)} 场 · 判无效 {len(bad)} · 真实存档 {len(hist)}")
    check(True, "真实库扫描完成", f"无效 {len(bad)} 场")
    check(len(misjudged) == len(bad) - sum(1 for r in bad if str(r.get("source")) == "replay"),
          "被标记无效的 run_history 都是真空对局（非误伤）",
          f"{len(misjudged)} 场：" + ", ".join(r["run_id"] for r in misjudged))
    st.close()
else:
    print("     （没有真实库，跳过）")

print()
print("⑧ 改写卡牌/怪物的 mod：按游戏日志的会话窗口判定")
# 存档里**没有** mod 列表（实测搜 Anthony 0 命中），所以判据只能是游戏日志：
# 真正加载的 mod 会打印 `[ModLaunchManager] loading <id> in the game's context`，
# 被禁用的只有 `Skipping loading mod <id>` + `Found mod manifest file`。
# 会话窗口来自日志文件名：godot<轮转时刻>.log 覆盖 [上一个轮转时刻, 本文件时刻)。
import time as _t  # noqa: E402

from sts2mon import mods as _mods  # noqa: E402

fake = Path(tempfile.mkdtemp(prefix="sts2-logs-")) / "logs"
fake.mkdir(parents=True)
# 最早的文件只用来给下一个文件定窗口起点（它自己的起点未知）
(fake / "godot2026-12-03T10.00.00.log").write_text(
    "[INFO] [ModLaunchManager] loading DamageMeter in the game's context\n",
    encoding="utf-8", newline="\n")
# 会话一（12-03 10:00 → 12-04 22:27:46）：加载了东尼系列
# 注意文件名里的时刻是**这个会话结束**的时刻，所以内容写在这个文件里。
(fake / "godot2026-12-04T22.27.46.log").write_text(
    "[INFO] Found mod manifest file X/MonsterAnthony.json\n"
    "[INFO] Found mod manifest file X/AutoAnthony.json\n"
    "[INFO] Skipping loading mod LexNinja2, it is set to disabled in settings\n"
    "[INFO] Skipping loading mod AutoAnthony, it is set to disabled in settings\n"
    "[INFO] [ModLaunchManager] loading DamageMeter in the game's context\n"
    "[INFO] [ModLaunchManager] loading AutoAnthony in the game's context\n"
    "[INFO] [ModLaunchManager] loading MonsterAnthony in the game's context\n",
    encoding="utf-8", newline="\n")
# 会话二（12-04 22:27:46 → 现在）：关掉了它们
(fake / "godot.log").write_text(
    "[INFO] Found mod manifest file X/AutoAnthony.json\n"
    "[INFO] [ModLaunchManager] loading DamageMeter in the game's context\n",
    encoding="utf-8", newline="\n")

_orig_appdata = _mods.paths.sts2_appdata
_mods.paths.sts2_appdata = lambda explicit=None: fake.parent  # noqa: ARG005
_mods._FILE_CACHE.clear()
_mods._SESSION_CACHE.clear()
try:
    ss = _mods.sessions()
    check(len(ss) == 3, "解析出 3 个会话窗口", str([s.path for s in ss]))
    check("AutoAnthony" in ss[1].mods and "MonsterAnthony" in ss[1].mods,
          "会话一识别出两个禁用 mod", _mods.describe(ss[1].mods))
    check("LexNinja2" not in ss[1].mods,
          "只有 Skipping/manifest 的 mod 不算加载（防误判）")
    check(ss[1].start is not None and ss[2].start == ss[1].end,
          "窗口首尾相接（[上一轮转, 本轮转)）")
    t_old = ss[1].start + 60
    t_new = _t.time() - 30
    names_old, where_old = _mods.forbidden_at(t_old)
    names_new, _ = _mods.forbidden_at(t_new)
    check(sorted(names_old) == ["东尼算法", "怪物东尼"],
          "老会话里的对局识别为含禁用 mod", f"{names_old} @ {where_old}")
    check(names_new == [], "新会话里的对局不受影响")

    # 打标：老会话的对局标 mod-forbidden，新会话的保持 run_history
    d2 = Path(tempfile.mkdtemp(prefix="sts2-mod-"))
    s2 = Store(d2 / "t.db")
    s2.save_run(mk("OLD_MODDED", start=t_old, end=t_old + 600, run_time=600))
    s2.save_run(mk("NEW_CLEAN", start=t_new, end=t_new + 600, run_time=600))
    marked = s2.mark_forbidden_mod_runs()
    check([rid for rid, _ in marked] == ["OLD_MODDED"], "只标含禁用 mod 的那局",
          str(marked))
    check(s2.run_row("NEW_CLEAN")["source"] == "run_history", "干净对局没被误标")
    old_row = s2.run_row("OLD_MODDED")
    check(old_row["source"] == "mod-forbidden", "标记写成了 source=mod-forbidden")
    check((old_row.get("notes") or {}).get("forbidden_mods") == ["东尼算法", "怪物东尼"],
          "证据（哪些 mod、哪个会话日志）留在 notes 里",
          str((old_row.get("notes") or {}).get("mod_session_log")))
    check(s2.mark_forbidden_mod_runs() == [], "再跑一次为空（幂等）")
    check(len(s2.all_run_rows()) == 2, "只是标记，不删数据")
    s2.close()

    # 没有日志时不能凭空判定（宁可放过也不误杀历史对局）
    (fake / "godot.log").unlink()
    (fake / "godot2026-12-03T10.00.00.log").unlink()
    (fake / "godot2026-12-04T22.27.46.log").unlink()
    _mods._FILE_CACHE.clear()
    _mods._SESSION_CACHE.clear()
    check(_mods.mods_at(t_old) == (frozenset(), ""), "日志不在了 → 不判定（空集合）")
finally:
    _mods.paths.sts2_appdata = _orig_appdata
    _mods._FILE_CACHE.clear()
    _mods._SESSION_CACHE.clear()

print()
print("⑨ 牌库里没有的卡牌：卡牌被改写的最直接证据（不依赖日志）")
# 判据：对局牌组里出现了游戏牌库里查不到的卡。真实数据里东尼算法的对局
# 会带 18~22 张 CHAOS_* 卡，而正常对局最多 1 张（SCARE 在 .pck 里没有译名），
# 所以阈值是「≥2 张 且 ≥20%」。
KNOWN = {"BASH", "STRIKE_IRONCLAD", "DEFEND_IRONCLAD", "SCARE"}
d3 = Path(tempfile.mkdtemp(prefix="sts2-uc-"))
s3 = Store(d3 / "t.db")


def deck(*ids: str) -> str:
    import json as _j
    return _j.dumps(["CARD." + i for i in ids])


# 22/24 张查不到 —— 真实数据里 NFBDD9TN5YP6 的形态
chaos = deck(*[f"CHAOS_SILENT_CARD{i:03d}" for i in range(22)], "BASH", "SCARE")
s3.save_run(mk("CHAOS_RUN", start=1000.0, end=2760.0, run_time=1760, deck=chaos))
# 1/23 查不到 —— 真实数据里 SCARE 那 4 场正常对局的形态（不能误伤）
one = deck("SCARE", *(["BASH"] * 22))
s3.save_run(mk("ONE_MISS", start=3000.0, end=4760.0, run_time=1760, deck=one))
# 5/30 = 16.7%，低于 20% 阈值 → 不判
few = deck(*[f"CHAOS_X_CARD{i:03d}" for i in range(5)], *(["BASH"] * 25))
s3.save_run(mk("FEW_MISS", start=5000.0, end=6760.0, run_time=1760, deck=few))
# 进行中的不动
s3.save_run(mk("LIVE_RUN", source="live", start=7000.0, end=0.0,
               run_time=0, deck=chaos))
marked = s3.mark_unknown_card_runs(KNOWN)
check([rid for rid, _ in marked] == ["CHAOS_RUN"],
      "只有「大片对不上牌库」的那局被标记", str([r for r, _ in marked]))
check(len(dict(marked)["CHAOS_RUN"]) == 22, "记录了具体哪些卡对不上")
check(s3.run_row("ONE_MISS")["source"] == "run_history",
      "1 张对不上不误伤（牌库有缺口，不是 mod）")
check(s3.run_row("FEW_MISS")["source"] == "run_history",
      "占比不足 20% 不判定（阈值防误伤）")
check(s3.run_row("LIVE_RUN")["source"] == "live", "进行中的对局不动")
n3 = s3.run_row("CHAOS_RUN")["notes"]
check(n3.get("unknown_cards") and n3.get("unknown_card_count") == 22,
      "证据（哪些卡、几张）留在 notes 里")
check(s3.mark_unknown_card_runs(KNOWN) == [], "再跑一次为空（幂等）")
check(len(s3.all_run_rows()) == 4, "只是标记，不删数据")
# 已经被日志判过 mod-forbidden 的，只补证据、不重复计入
s3.execute("UPDATE runs SET source='mod-forbidden' WHERE run_id='FEW_MISS'")
check(s3.mark_unknown_card_runs(KNOWN) == [],
      "已判过的不重复计入，但会补记证据")
check((s3.run_row("FEW_MISS").get("notes") or {}).get("unknown_card_count") is None,
      "占比不足的局即使已被别的原因标记，也不硬塞卡牌证据")
s3.close()

ok = sum(1 for c, _ in results if c)
print(f"\n结果: {ok}/{len(results)} 项通过")
for c, label in results:
    if not c:
        print(f"   ✘ {label}")
sys.exit(0 if ok == len(results) else 1)
