"""A walk through a town in the real game with nobody at the keyboard: stand at a church, a school, a petrol station, a tall block,
a house…, look round, and say what is wrong there. One start of the game for all of the stops; the game and its world are a copy
of their own (game_session), the saves of the player are not touched.

A stop: {kind, x, y, z, top, name}; what is found there: {…, loaded, stairs: [ok, all], bad_stairs: [[x, y, z]], containers, empty,
items, rooms: {name: [containers, items]}, zombies, cars, fps, shot, problems: [code, …]}.
"""
from __future__ import annotations

import math
import re
import time

from . import houses, lotsrc, needs, services

C = lotsrc.CELL
STOPS = 10
APART = 300  # squares between two stops, when the town is big enough
STALLS = 8  # so many places for cars must hold at least one car
LOOK = 28  # squares to each side of the player: what the game keeps loaded with some to spare
ORDER = ("church", "school", "medical", "fuel", "police", "fire", "library", "food", "bank", "theatre")
NO_FLOOR = 25  # squares without ground at one stop: the holes over the stairs of cellars are not counted
SLOW = 20  # frames a second

PROBE = r"""local R,TOP=%d,%d local p=getPlayer() local px,py=math.floor(p:getX()),math.floor(p:getY()) local c=getCell()
local n,nofl,cont,emp,items,veh,st,bad,seen,byr,cars=0,0,0,0,0,0,0,0,{},{},{}
local where=""
for z=-1,TOP do for x=px-R,px+R do for y=py-R,py+R do local q=c:getGridSquare(x,y,z) if q then
if z==0 then n=n+1 if not q:getFloor() then local d=c:getGridSquare(x,y,-1) if not (d and d:HasStairs()) then nofl=nofl+1 end end local v=q:getVehicleContainer() if v and not cars[v] then cars[v]=true veh=veh+1 end end
local dx,dy=0,0 if q:HasStairTopNorth() then dy=-1 elseif q:HasStairTopWest() then dx=-1 end
if dx+dy~=0 then st=st+1 local e=c:getGridSquare(x+dx,y+dy,z+1) if not e or not e:getFloor() or e:isSolid() or e:isSolidTrans() then bad=bad+1 if bad<6 then where=where..x..","..y..","..z..";" end end end
local r=q:getRoom() local rn=r and r:getName() or "-" local o=q:getObjects() for i=0,o:size()-1 do local k=o:get(i):getContainer() if k then
cont=cont+1 local m=k:getItems():size() items=items+m if m==0 then emp=emp+1 end local b=byr[rn] or {0,0} b[1]=b[1]+1 b[2]=b[2]+m byr[rn]=b end end
end end end end
local s="" for k,v in pairs(byr) do s=s..k..":"..v[1]..":"..v[2]..";" end
return "at="..px..","..py.."|squares="..n.."|nofloor="..nofl.."|stairs="..st.."|badstairs="..bad.."|where="..where.."|containers="..cont.."|empty="..emp.."|items="..items.."|cars="..veh.."|zombies="..c:getZombieList():size().."|fps="..math.floor(getAverageFPS()).."|rooms="..s"""
READY = ("lua local p=getPlayer() p:setGodMod(true) p:setInvisible(true) p:setGhostMode(true) "
         "local c=getCore() for i=1,8 do c:doZoomScroll(0,1) end return 1")
RUN = "lua UIManager.getSpeedControls():SetCurrentGameSpeed(1) return 1"  # a paused game loads no map round the player


def buildings(folder) -> list[dict]:
    """All the houses of a finished map: {box, names, top, main: {need: (x, y) in its room on the ground}}."""
    out = []
    for f in sorted(folder.glob("*.lotheader")):
        cx, cy = map(int, f.stem.split("_"))
        rooms, all_ = houses.read_header(f.read_bytes())[:2]
        for b in all_:
            rects = [(rooms[i][0], rooms[i][1], r) for i in b for r in rooms[i][2]]
            ground = [(n, r) for n, z, r in rects if z == 0]
            if not ground:
                continue
            x, y = min(r[0] for _, r in ground), min(r[1] for _, r in ground)
            big = {}
            for n, r in ground:
                if n not in big or r[2] * r[3] > big[n][2] * big[n][3]:
                    big[n] = r
            mid = {n: (cx * C + r[0] + r[2] // 2, cy * C + r[1] + r[3] // 2) for n, r in big.items()}
            out.append({"box": (cx * C + x, cy * C + y, max(r[0] + r[2] for _, r in ground) - x, max(r[1] + r[3] for _, r in ground) - y),
                        "names": {n for n, _, _ in rects}, "top": max(z for _, z, _ in rects), "mid": mid})
    return out


def car_park(mod) -> tuple | None:
    """The biggest car park of a saved mod: (x, y, how many places)."""
    best = None
    for f in mod.glob("42/media/lua/server/*/WorldEdZones.lua"):
        at: dict = {}
        for q in re.findall(r'type = "ParkingStall", x = (-?\d+), y = (-?\d+), z = 0, w = (\d+), h = (\d+)', f.read_text(encoding="utf-8")):
            x, y, w, h = map(int, q)
            at.setdefault((x // 32, y // 32), []).append((w * h // 15, x + w // 2, y + h // 2))
        for all_ in at.values():
            n = sum(v[0] for v in all_)
            if n >= STALLS and (not best or n > best[2]):
                best = (*max(all_)[1:], n)
    return best


def _is(kind: str, b: dict) -> tuple | None:
    """A square of the house to stand on, if it is of this kind."""
    if kind == "tall":
        return next(iter(b["mid"].values())) if b["top"] >= 4 else None
    if kind == "home":
        return b["mid"].get("livingroom") or b["mid"].get("bedroom") if b["top"] <= 1 and b["names"] & {"bedroom", "livingroom"} else None
    if kind == "industry":
        return next((b["mid"][n] for n in ("factory", "warehouse", "factorystorage") if n in b["mid"]), None)
    if kind != "school" and b["top"] > 2 and b["names"] & {"bedroom"}:  # a shop below flats is looked at with the flats
        return None
    return next((b["mid"][n] for n in services.KINDS[kind]["rooms"] if n in b["mid"]), None)


def stops(folder, most: int = STOPS, spawn: tuple | None = None, cars: tuple | None = None, town_cells: set | None = None) -> list[dict]:
    """The places worth a look, each kind once, where the town is dense and not all in one street, on the shortest way round.
    town_cells: the cells of a new town. The map has others too: those of the game its link road goes through, with the game's own houses."""
    all_ = buildings(folder)
    all_ = [b for b in all_ if (b["box"][0] // C, b["box"][1] // C) in town_cells] or all_ if town_cells else all_
    if not all_:
        return []
    got: list[dict] = [{"kind": "cars", "x": cars[0], "y": cars[1], "z": 0, "top": 0, "stalls": cars[2]}] if cars else []
    town: dict = {}
    for b in all_:
        k = b["box"][0] // 64, b["box"][1] // 64
        town[k] = town.get(k, 0) + 1
    dense = lambda at: sum(town.get((at[0] // 64 + i, at[1] // 64 + j), 0) for i in (-1, 0, 1) for j in (-1, 0, 1))  # noqa: E731
    for kind in ("tall", "home", "industry", *ORDER):
        if len(got) >= most:
            break
        found = [(at, b) for b in all_ if (at := _is(kind, b))]
        if not found:
            continue
        away = lambda at: min((math.dist(at, (q["x"], q["y"])) for q in got), default=APART)  # noqa: E731
        at, b = max(found, key=lambda v: (min(APART, away(v[0])), v[1]["top"] if kind == "tall" else 0, dense(v[0]), v[0]))
        got.append({"kind": kind, "x": at[0], "y": at[1], "z": 0, "top": b["top"]})
    if not got:
        return []
    here, way = spawn or (got[0]["x"], got[0]["y"]), []
    while got:
        way.append(got.pop(min(range(len(got)), key=lambda i: math.dist(here, (got[i]["x"], got[i]["y"])))))
        here = way[-1]["x"], way[-1]["y"]
    return way


def read(answer: str) -> dict:
    """The answer of PROBE as numbers."""
    v = dict(p.split("=", 1) for p in answer.split("|") if "=" in p)
    num = lambda k: int(float(v.get(k) or 0))  # noqa: E731
    rooms = {n: [int(float(a)), int(float(b))] for n, a, b in (q.rsplit(":", 2) for q in v.get("rooms", "").split(";") if q.count(":") >= 2)}
    return {"squares": num("squares"), "no_floor": num("nofloor"), "stairs": num("stairs"), "bad_stairs": num("badstairs"),
            "where": [[int(float(c)) for c in q.split(",")] for q in v.get("where", "").split(";") if q], "containers": num("containers"),
            "empty": num("empty"), "items": num("items"), "cars": num("cars"), "zombies": num("zombies"), "fps": num("fps"), "rooms": rooms}


def problems(s: dict) -> list[str]:
    """What is wrong at a stop, as codes; the window says them in words (tour.p_<code>)."""
    if s.get("error") or s["squares"] < .9 * (2 * LOOK + 1) ** 2:
        return ["loading"]
    out = []
    if s["no_floor"] > NO_FLOOR:
        out.append("floor")
    if s["bad_stairs"]:
        out.append("stairs")
    if s["top"] >= 1 and not s["stairs"]:
        out.append("nostairs")
    want = services.KINDS[s["kind"]]["rooms"] if s["kind"] in services.KINDS else ()
    mine = [s["rooms"][n] for n in want if n in s["rooms"]]
    if mine and not sum(q[1] for q in mine) or not s["items"] and s["kind"] != "cars":
        out.append("loot")
    if s["kind"] == "cars" and not s["cars"]:
        out.append("cars")
    if 0 < s["fps"] < SLOW:
        out.append("slow")
    return out


def _errors(g, sid: str) -> list[str]:
    from . import gamerun
    log = g._get(sid)["profile"] / "console.txt"
    return gamerun.findings(log)[:12] if log.exists() else []


def walk(mods: list[str], way: list[dict], tell=lambda n, stop: None, halted=lambda: False) -> dict:
    """Start the game, go round, stop the game. {stops, errors: lines of its log, zombies, state}."""
    from . import game_session as g
    from . import gamerun
    s = g.start(mods, way[0]["x"], way[0]["y"], 0, wait=False, zombies=4)
    sid, seen, last = s["id"], [], time.monotonic() + 440
    try:
        while (s := g.info(sid))["state"] == "starting" and not halted() and time.monotonic() < last:
            time.sleep(1)
        if halted():
            raise gamerun.Halted("Перевірку в грі зупинено")
        if s["state"] != "running":
            return {"stops": [], "state": s["state"], "errors": _errors(g, sid), "zombies": 0}
        g.cmd(sid, "ui off")
        g.cmd(sid, READY)
        for i, q in enumerate(way):
            tell(i, q)
            seen.append(_look(g, sid, q, i, halted))
            if halted():
                raise gamerun.Halted("Перевірку в грі зупинено")
            if g.info(sid)["state"] != "running":
                break
        state = g.info(sid)["state"]
    finally:
        g.stop(sid)
    return {"stops": seen, "state": "done" if len(seen) == len(way) and state == "running" else "closed",
            "errors": _errors(g, sid), "zombies": max((q.get("zombies", 0) for q in seen), default=0)}


def _look(g, sid: str, q: dict, i: int, halted) -> dict:
    g.cmd(sid, RUN)
    g.cmd(sid, f"tp {q['x']} {q['y']} {q['z']}")
    ask, before, got, end = "lua " + " ".join((PROBE % (LOOK, min(q["top"], 12))).split("\n")), None, {**read(""), "error": ""}, time.monotonic() + 30
    while time.monotonic() < end and not halted():  # until all is there and nothing more is being added
        time.sleep(3)
        r = g.cmd(sid, ask, 40)
        got = {**read(str(r["answer"])), "error": ""} if r["ok"] else {"error": str(r["answer"])[:200], **read("")}
        now = got["squares"], got["containers"], got["items"]
        if now == before and now[0] >= .9 * (2 * LOOK + 1) ** 2:
            break
        before = now
    s = {**q, **got}
    s["shot"] = g.shot(sid, f"tour_{i + 1}.png").get("file")
    s["problems"] = problems(s)
    return s
