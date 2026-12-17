"""Self-test of the worlded MCP server as a real MCP client sees it (stdio).

Checks: the server starts, lists its tools (optional modules loaded), answers read calls
(status, coordinates, game maps, basement catalog), and refuses a write into the game folder.
Nothing is written outside temp\\runs. Run: .venv\\Scripts\\python.exe selftest.py
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
EXPECTED = {"worlded_status", "projects_list", "game_maps_list", "world_coords", "world_describe",
            "building_describe", "cellmap_describe", "lots_describe_cell", "lots_set_square",
            "backups_list", "render_world_area", "render_world_map", "map_viewer", "render_building_plan",
            "world_generate_lots", "game_preview", "basements_catalog", "basement_mod_write",
            "render_building_iso", "editor_info", "editor_towns", "editor_view", "editor_closeup",
            "editor_buildings_in", "editor_building_at", "editor_cell_buildings", "editor_catalog",
            "editor_catalog_preview", "editor_check", "editor_find_spots", "editor_house_basements", "editor_house_spots", "editor_houses", "editor_house_preview", "editor_house_places", "editor_projects", "editor_project_open",
            "editor_project_new", "editor_project_rename", "editor_place", "editor_move", "editor_remove", "editor_undo", "editor_redo",
            "editor_build_mod", "editor_test_start", "editor_test_status", "editor_open_window",
            "editor_game_start", "editor_game_status", "editor_game_cmd", "editor_game_shot", "editor_game_stop",
            "editor_kits", "editor_kit_place",
            "editor_house_copy_check", "editor_house_copy", "editor_house_copy_remove",
            "editor_house_demolish_check", "editor_house_demolish", "editor_house_demolish_remove",
            "editor_area_clear_check", "editor_area_clear", "editor_area_clear_remove",
            "editor_mods_available", "editor_mod_open", "editor_mod_convert",
            "editor_workshop_list", "editor_workshop_download", "editor_workshop_status"}


def text(res) -> str:
    return "\n".join(getattr(c, "text", "") for c in res.content)


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=["-I", str(HERE / "server.py")],
                                   env={"PYTHONUTF8": "1", "SYSTEMROOT": r"C:\Windows"})
    fails = []

    def check(name, ok, info=""):
        print(("PASS " if ok else "FAIL ") + name + (f": {info}" if info else ""))
        if not ok:
            fails.append(name)

    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            check("tools listed", EXPECTED <= names, f"{len(names)} tools; missing {sorted(EXPECTED - names)}")

            st = json.loads(text(await s.call_tool("worlded_status", {})))
            check("status", not st.get("optional_modules_missing"), json.dumps(st.get("optional_modules_missing")))

            c = json.loads(text(await s.call_tool("world_coords", {"x": 6081, "y": 5344})))
            check("coords", c["cell"] == [23, 20], json.dumps(c["cell"]))

            m = text(await s.call_tool("game_maps_list", {}))
            check("game maps", "Riverside" in m)

            b = json.loads(text(await s.call_tool("basements_catalog", {"pattern": "coldwar"})))
            check("basement catalog", b["basements"] and b["basements"][0]["levels"] == 4)

            r = json.loads(text(await s.call_tool("editor_check", {"name": "lot_basement_coldwar_bunker_01",
                                                                   "x": 5997, "y": 5414})))
            check("editor check (free spot)", r["status"] in ("ok", "warn") and not r["problems"], r["status"])
            r = json.loads(text(await s.call_tool("editor_check", {"name": "lot_basement_coldwar_bunker_01",
                                                                   "x": 6081, "y": 5344})))
            check("editor check (inside a house)", r["status"] == "block", r["status"])
            r = json.loads(text(await s.call_tool("editor_building_at", {"x": 6082, "y": 5345})))
            check("editor building at", r["lot"] and r["lot"]["type"] == "home", json.dumps(r.get("lot"))[:120])
            res = await s.call_tool("editor_view", {"x": 5950, "y": 5350, "width": 200, "height": 150,
                                                    "style": "buildings"})
            check("editor view image", any(getattr(c, "type", "") == "image" for c in res.content))

            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from pzwe import config
            game = str(config.GAME_MAPS / "Muldraugh, KY")
            res = await s.call_tool("lots_set_square", {"directory": game, "cell_x": 23, "cell_y": 20,
                                                        "x": 0, "y": 0, "z": 0, "tiles": ["x_0"]})
            check("write into the game refused", res.isError and "protected" in text(res), text(res)[:120])
    print("RESULT:", "OK" if not fails else f"{len(fails)} failed: {fails}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
