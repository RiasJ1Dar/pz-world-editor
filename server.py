"""MCP server "worlded": Project Zomboid map projects for Claude.

Reads and changes PZ Mapping Tools files (WorldEd .pzw, BuildingEd .tbx, TileZed .tmx),
compiled lots through their text sources, renders previews, drives WorldEd's
Generate Lots and the in-game preview, and scaffolds basement mods.
Writes go only to <work folder>\\{projects,mods,temp\\runs,temp\\worlded-imports} and every change
is backed up first (<folder>\\.worlded-mcp-backup\\<stamp>\\).

Run: .venv\\Scripts\\python.exe -I server.py   (stdio)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from pzwe import backup, config, editor_cli, lotsrc, projects, pzw, tbx, tmx  # noqa: E402

INSTRUCTIONS = """\
Project Zomboid (Build 42) map editing through PZ Mapping Tools files.
- Start with worlded_status, then projects_list / game_maps_list.
- Never edit game files: copy cells first (lots_copy_game_cells) or work in projects/mods/temp\\runs.
- Every write makes a backup; backups_list / backup_restore undo changes.
- Compiled lots: lots_* tools edit the *.source text files; call lots_import afterwards
  to rebuild the binaries (rebuild_navigation=true if walls or floors changed).
- Coordinates: world tile = cell*256 + local; world_coords converts.
- Render a picture to check your work: render_cell_map, render_lot_area, render_building.
"""

mcp = FastMCP("worlded", instructions=INSTRUCTIONS)


# ------------------------------------------------------------------ overview

@mcp.tool()
def worlded_status() -> dict:
    """Paths, editor version, tiles folder, writable and protected folders."""
    tiles = config.shared_tiles_dir()
    sheets = len(list(Path(tiles, "2x").glob("*.png"))) if tiles and Path(tiles, "2x").is_dir() else 0
    return {
        "editor": editor_cli.versions(),
        "game_dir": str(config.GAME_DIR), "game_found": config.GAME_DIR.is_dir(),
        "tiles_dir": tiles, "tile_sheets_2x": sheets,
        "writable_roots": [str(p) for p in config.WRITE_ROOTS],
        "protected_roots": [str(p) for p in config.FORBIDDEN_ROOTS],
        "runs_dir": str(config.RUNS_DIR),
        "optional_modules_missing": _missing,
    }


@mcp.tool()
def projects_list(roots: list[str] | None = None, kinds: list[str] | None = None, limit: int = 300) -> dict:
    """Find editor projects: worlds (.pzw), buildings (.tbx), cell maps (.tmx) and lot folders.

    roots: folders to search (default: Zomboid projects, mods, temp\\runs).
    kinds: any of world, building, cell_map, lots."""
    return projects.list_projects(roots, kinds, limit=limit)


@mcp.tool()
def game_maps_list(maps_dir: str | None = None) -> dict:
    """The game's media/maps folders (or a mod's maps folder): title, cells, cell range, files."""
    return projects.list_game_maps(maps_dir)


@mcp.tool()
def world_coords(x: int | None = None, y: int | None = None, cell_x: int | None = None,
                 cell_y: int | None = None, local_x: int = 0, local_y: int = 0) -> dict:
    """Convert world tile x,y to cell/local/chunk (or cell + local back to world)."""
    return projects.world_coords(x, y, cell_x, cell_y, local_x, local_y)


# ------------------------------------------------------------------ WorldEd .pzw

@mcp.tool()
def world_describe(path: str, cells_limit: int = 500) -> dict:
    """A WorldEd project (.pzw): size, cells with their .tmx, lots/objects counts, Generate Lots settings."""
    return pzw.describe_world(path, cells_limit)


@mcp.tool()
def world_cell(path: str, x: int, y: int) -> dict:
    """One cell of a .pzw: its .tmx, placed lots (buildings .tbx) and objects (zones, spawn points)."""
    return pzw.describe_cell(path, x, y)


@mcp.tool()
def world_edit_lot(path: str, cell_x: int, cell_y: int, action: str, index: int | None = None,
                   tbx: str | None = None, x: int | None = None, y: int | None = None,
                   level: int | None = None, width: int | None = None, height: int | None = None) -> dict:
    """Add, move or remove a lot (building .tbx placed in a cell). action: add | move | remove.
    x,y are tiles inside the cell; index from world_cell."""
    return pzw.edit_lot(path, cell_x, cell_y, action, index, tbx, x, y, level, width, height)


@mcp.tool()
def world_edit_object(path: str, cell_x: int, cell_y: int, action: str, index: int | None = None,
                      type: str | None = None, group: str | None = None, name: str | None = None,
                      x: int | None = None, y: int | None = None, level: int | None = None,
                      width: int | None = None, height: int | None = None,
                      properties: dict | None = None) -> dict:
    """Add, update or remove a cell object (zone, spawn point...). action: add | update | remove.
    type must be one of the project's object types (world_describe -> objecttypes).
    properties: {name: value}; value null removes the property."""
    return pzw.edit_object(path, cell_x, cell_y, action, index, type, group, name, x, y, level,
                           width, height, properties)


@mcp.tool()
def world_set_generate_lots(path: str, export_dir: str | None = None, tiledef_folder: str | None = None,
                            zombie_spawn_map: str | None = None, world_origin_x: int | None = None,
                            world_origin_y: int | None = None, threads: int | None = None,
                            preserve_placed_trees: bool | None = None, text_sources: bool | None = None) -> dict:
    """Change the project's Generate Lots settings (export folder, tile definitions, origin, threads)."""
    origin = (world_origin_x, world_origin_y) if world_origin_x is not None and world_origin_y is not None else None
    return pzw.set_generate_lots(path, export_dir, tiledef_folder, zombie_spawn_map, origin, threads,
                                 preserve_placed_trees, text_sources)


# ------------------------------------------------------------------ BuildingEd .tbx

@mcp.tool()
def building_describe(path: str, with_grids: bool = False) -> dict:
    """A building (.tbx): size, floors, rooms (name, RoomDef, tiles), furniture. with_grids adds room grids."""
    return tbx.describe_building(path, with_grids)


@mcp.tool()
def building_edit_room(path: str, room: str, name: str | None = None, internal_name: str | None = None,
                       color: str | None = None, tiles: dict | None = None) -> dict:
    """Change a room: display name, internal name (RoomDef type, e.g. kitchen), colour, palette tiles.
    room: 1-based id or current name / internal name."""
    return tbx.edit_room(path, room, name, internal_name, color, tiles)


@mcp.tool()
def building_paint_rooms(path: str, level: int, x: int, y: int, width: int, height: int, room: str) -> dict:
    """Assign a rectangle of a floor to a room ('0' or 'none' clears it)."""
    return tbx.paint_rooms(path, level, x, y, width, height, room)


# ------------------------------------------------------------------ TileZed .tmx

@mcp.tool()
def cellmap_describe(path: str) -> dict:
    """A cell map (.tmx): tilesets, layers per level with tile counts and most used tiles."""
    return tmx.describe_tmx(path)


@mcp.tool()
def cellmap_objects(path: str, layer_filter: str | None = None) -> list[dict]:
    """Objects of a .tmx's object layers (RoomDefs, zones), optionally filtered by layer name."""
    return tmx.list_objects(path, layer_filter)


@mcp.tool()
def cellmap_tiles_at(path: str, x: int, y: int, level: int | None = None) -> dict:
    """All tiles stacked on one square of a .tmx (every layer, or one level)."""
    return tmx.tiles_at(path, x, y, level)


@mcp.tool()
def cellmap_set_tile(path: str, x: int, y: int, level: int, layer: str, tile: str | None = None) -> dict:
    """Put a tile (e.g. floors_exterior_street_01_16) on one square of a layer; tile null erases it."""
    return tmx.set_tile(path, x, y, level, layer, tile)


# ------------------------------------------------------------------ compiled lots

@mcp.tool()
def lots_copy_game_cells(cells: list[str], dest: str, map_folder: str = "Muldraugh, KY") -> dict:
    """Copy vanilla lot files of cells (e.g. ['26_38']) into a writable folder for reading or editing."""
    return lotsrc.copy_game_cells(cells, dest, map_folder)


@mcp.tool()
def lots_describe_cell(directory: str, x: int, y: int, rooms_limit: int = 400) -> dict:
    """Buildings and rooms of a compiled cell (exports text sources on first use)."""
    return lotsrc.describe_cell(directory, x, y, rooms_limit)


@mcp.tool()
def lots_find_rooms(directory: str, pattern: str, limit: int = 200) -> list[dict]:
    """Rooms whose name matches a glob ('bunker', '*kitchen*') in every cell of a lot folder."""
    return lotsrc.find_rooms(directory, pattern, limit)


@mcp.tool()
def lots_get_square(directory: str, cell_x: int, cell_y: int, x: int, y: int, z: int = 0) -> dict:
    """Tiles and room of one square of a compiled cell (x,y inside the cell)."""
    return lotsrc.get_square(directory, cell_x, cell_y, x, y, z)


@mcp.tool()
def lots_set_square(directory: str, cell_x: int, cell_y: int, x: int, y: int, z: int,
                    tiles: list[str], room: int | None = None) -> dict:
    """Replace the tile stack of one square (bottom to top); [] clears it. Then call lots_import."""
    return lotsrc.set_square(directory, cell_x, cell_y, x, y, z, tiles, room)


@mcp.tool()
def lots_rename_room(directory: str, cell_x: int, cell_y: int, room: int, name: str) -> dict:
    """Rename a room (its RoomDef type) in a compiled cell. Then call lots_import."""
    return lotsrc.rename_room(directory, cell_x, cell_y, room, name)


@mcp.tool()
def lots_export_sources(directory: str) -> dict:
    """WorldEd --export-lot-sources: write *.source text files for every cell of the folder."""
    return lotsrc.export_sources(directory)


@mcp.tool()
def lots_import(directory: str, rebuild_navigation: bool = False, tiledefs: list[str] | None = None) -> dict:
    """WorldEd --import-lot-sources: rebuild lotheader/lotpack/chunkdata from the *.source files
    (binaries are backed up). rebuild_navigation recalculates walking data; tiledefs are .tiles files."""
    return lotsrc.import_sources(directory, rebuild_navigation, tiledefs)


# ------------------------------------------------------------------ backups

@mcp.tool()
def backups_list(path: str) -> list[dict]:
    """Backups made by this server for a file (or every file of a folder), newest first."""
    return backup.list_backups(path)


@mcp.tool()
def backup_restore(path: str, stamp: str) -> dict:
    """Put back the files saved under a backup stamp (the current versions are backed up first)."""
    return backup.restore_backup(path, stamp)


# ------------------------------------------------------------------ optional parts

def _register_optional() -> None:
    """Tools in modules that need extra packages or Windows-only APIs."""
    for name in ("render", "worldmap", "gui", "preview", "basements", "editor_api"):
        try:
            mod = __import__(f"pzwe.{name}", fromlist=["register"])
        except ImportError as ex:  # pragma: no cover - reported by worlded_status
            _missing[name] = str(ex)
            continue
        mod.register(mcp)


_missing: dict[str, str] = {}
_register_optional()


if __name__ == "__main__":
    mcp.run()
