"""判断「某一局用了哪些 mod」，用来排除改写卡牌/怪物的对局。

**为什么只能从游戏日志读**：三处可能有 mod 痕迹的地方里，只有日志可靠 ——

1. 存档 `history/*.run`：顶层键只有 seed/players/acts/combats/... ，
   实测搜 `Anthony` 0 命中，**没有** mod 列表。
2. `analytics/*.json` 里确实有 `mods: ["DamageMeter@1.14.7"]`，
   但那批文件是 Steam 上传失败留下的残渣，同步成功即删 —— 覆盖不到当天。
3. `ModLaunchManager/accounts/steam/<id>/mod_launch_last_plan.json`
   有 `entries[].enabled`，但只保留**最后一次**启动的计划。

日志则是一局一个会话、始终在场：

* 真正加载了某个 mod 会打印
  `[ModLaunchManager] loading <id> in the game's context`
  （没有 ModLaunchManager 时退回 `Loading assembly DLL <...>/<id>.dll`）。
* 被禁用的 mod 只有 `Skipping loading mod <id>, it is set to disabled in settings`
  和 `Found mod manifest file ...` —— 光看 manifest 会把**没启用**的 mod
  也算进来（实测 LexNinja2、CEdefect、STS2_WineFox 的 manifest 都在，
  但它们是被禁用的），所以判据必须是 loading 行。

**会话窗口**：Godot 每次启动把上一个 `godot.log` 改名成
`godot<轮转时刻>.log` —— 文件名里的时间是这个会话**结束**的时刻，
当前 `godot.log` 覆盖「最近一次轮转 → 现在」。按文件名时间排序后，
每个文件覆盖 `[上一个文件的时刻, 本文件的时刻)`；对局的 `start_time`
落在哪个窗口，就是那个会话加载的 mod。
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import paths

# --------------------------------------------------------------- 禁用名单

#: 会重写卡牌/怪物、让对局数据失去可比性的 mod。
#: 键是 mod id（日志里 loading 行打印的那个），值是给人看的中文名。
#:
#: * `AutoAnthony`（东尼算法）每局随机重写所有卡牌效果；
#: * `MonsterAnthony`（怪物东尼）每局随机重写怪物的名字、招式、意图、能力与血量。
#: 两者都 `affects_gameplay: true`，对局里的伤害、卡牌表现、死亡热点全部失真。
FORBIDDEN_MODS: dict[str, str] = {
    "AutoAnthony": "东尼算法",
    "MonsterAnthony": "怪物东尼",
}


def _override_path() -> Path:
    return paths.data_dir() / "forbidden_mods.json"


def forbidden() -> dict[str, str]:
    """当前生效的禁用名单（默认值 + `<数据目录>/forbidden_mods.json` 覆盖）。

    配置文件形如 `{"某个ModId": "中文说明"}`；值为空串表示只想静音不想要说明。
    文件坏掉时静默用默认名单 —— 判定依据缺失不该让整个仪表盘挂掉。
    """
    merged = dict(FORBIDDEN_MODS)
    p = _override_path()
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return merged
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(k, str) and k:
                    merged[k] = str(v or "")
    return merged


# --------------------------------------------------------------- 日志解析

_LOG_NAME = re.compile(r"^godot(\d{4})-(\d{2})-(\d{2})T(\d{2})\.(\d{2})\.(\d{2})\.log$")
_RE_MLM = re.compile(r"\[ModLaunchManager\] loading (\S+) in the game")
_RE_DLL = re.compile(r"Loading assembly DLL (.+?)\.dll\s*$")

#: 启动段远在 1000 行以内（实测 mod 加载收尾在第 660 行左右）；
#: 留足余量又不至于把 10MB 的整份日志读进内存。
_MAX_LINES = 6000

_FILE_CACHE: dict[tuple[str, int, int], frozenset[str]] = {}
_SESSION_CACHE: dict[tuple, list["Session"]] = {}


@dataclass(frozen=True)
class Session:
    """一次游戏会话（一次启动到下一次启动）。"""

    start: float | None      # 窗口起点；最早那个文件没有起点，为 None
    end: float               # 窗口终点（轮转时刻，或现在的 godot.log）
    mods: frozenset[str]     # 这次会话真正加载的 mod id
    path: str                # 日志文件名（排查用）

    def covers(self, ts: float) -> bool:
        if self.start is None:
            return False          # 起点未知 → 不据此判定（宁可放过）
        return self.start <= ts <= self.end


def _logs_dir() -> Path:
    return paths.sts2_appdata() / "logs"


def _name_time(name: str) -> float | None:
    m = _LOG_NAME.match(name)
    if not m:
        return None
    y, mo, d, hh, mm, ss = (int(x) for x in m.groups())
    try:
        return time.mktime((y, mo, d, hh, mm, ss, 0, 0, -1))
    except (OverflowError, ValueError):
        return None


def read_session_mods(path: Path) -> frozenset[str]:
    """读一个日志文件启动段里真正加载的 mod id 集合（带缓存）。"""
    try:
        st = path.stat()
    except OSError:
        return frozenset()
    key = (str(path), int(st.st_size), int(st.st_mtime))
    hit = _FILE_CACHE.get(key)
    if hit is not None:
        return hit
    mlm: list[str] = []
    dll: list[str] = []
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            for i, line in enumerate(f):
                if i >= _MAX_LINES:
                    break
                if "ModLaunchManager] loading " in line:
                    m = _RE_MLM.search(line)
                    if m:
                        mlm.append(m.group(1))
                elif "Loading assembly DLL" in line:
                    m = _RE_DLL.search(line.rstrip("\r\n"))
                    if m:
                        dll.append(Path(m.group(1).strip()).stem)
    except OSError:
        return frozenset()
    # 有 ModLaunchManager 就只信它：没有它的时候才退回 dll 名，
    # 因为 dll 文件名不一定等于 mod id。
    mods = frozenset(mlm or dll)
    if len(_FILE_CACHE) > 64:
        _FILE_CACHE.clear()
    _FILE_CACHE[key] = mods
    return mods


def sessions() -> list[Session]:
    """把 logs 目录还原成会话窗口列表（按时间升序）。"""
    d = _logs_dir()
    if not d.is_dir():
        return []
    try:
        entries = sorted(p for p in d.iterdir() if p.suffix == ".log" and p.is_file())
    except OSError:
        return []
    snapshot = tuple((p.name, int(p.stat().st_size), int(p.stat().st_mtime))
                     for p in entries if p.exists())
    hit = _SESSION_CACHE.get(snapshot)
    if hit is not None:
        return hit
    now = time.time()
    raw: list[tuple[float, Path]] = []
    for p in entries:
        end = _name_time(p.name)
        if end is None:
            # 没有时间戳的就是当前会话的 godot.log：覆盖到「现在」
            raw.append((now, p))
        else:
            raw.append((end, p))
    raw.sort(key=lambda x: x[0])
    out: list[Session] = []
    prev: float | None = None
    for end, p in raw:
        out.append(Session(start=prev, end=end,
                           mods=read_session_mods(p), path=p.name))
        prev = end
    if len(_SESSION_CACHE) > 4:
        _SESSION_CACHE.clear()
    _SESSION_CACHE[snapshot] = out
    return out


def mods_at(ts: float | None) -> tuple[frozenset[str], str]:
    """`ts` 这一局所在的会话加载了哪些 mod。返回 (集合, 证据文件名)。

    落在已知窗口之外（日志已经轮转掉了）时返回空集合 —— 没有证据就不下结论，
    宁可放过也不误杀历史对局。
    """
    if not ts:
        return frozenset(), ""
    for s in sessions():
        if s.covers(float(ts)):
            return s.mods, s.path
    return frozenset(), ""


def forbidden_at(ts: float | None) -> tuple[list[str], str]:
    """`ts` 这一局用了哪些禁用 mod。返回 (中文名列表, 证据文件名)。"""
    mods, where = mods_at(ts)
    if not mods:
        return [], ""
    want = forbidden()
    names = [want.get(m) or m for m in sorted(mods) if m in want]
    return names, where


def current() -> tuple[frozenset[str], str]:
    """当前正在跑的会话加载了哪些 mod（游戏没开时返回最后一条窗口）。"""
    ss = sessions()
    return (ss[-1].mods, ss[-1].path) if ss else (frozenset(), "")


def forbidden_now() -> tuple[list[str], str]:
    mods, where = current()
    want = forbidden()
    return ([want.get(m) or m for m in sorted(mods) if m in want], where)


def describe(ids: list[str] | set[str]) -> str:
    """把 mod id 列表变成一行中文（`doctor` 用）。"""
    want = forbidden()
    out = []
    for i in sorted(ids):
        note = want.get(i)
        out.append(f"{i}（{note}）" if note else i)
    return "、".join(out)
