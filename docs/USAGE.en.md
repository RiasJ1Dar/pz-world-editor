# Usage guide

[← README](../README.md#english) · [Українською](USAGE.md)

The window's interface is in Ukrainian or English (the language button is in the top bar). The labels quoted below are given in Ukrainian with a translation, so you can find each button in either language. Screenshots are in the [Ukrainian guide](USAGE.md).

## Window

The «Редактор світу» shortcut (or `WorldEditor.cmd` from source) opens the editor in an Edge app window with its own profile. Closing the window ends the program. Without Edge, it opens in your default browser at `http://127.0.0.1:48790/`.

- **Top bar**: map views «Місцевість» (terrain), «Типи будівель» (building types) and «3D»; «Місто…» (go to a town); `x, y` + «Перейти» (go to a square).
- **Right panel**: «Об'єкт» (what you clicked), «Каталог» (catalog), «Проєкт» (your mod).
- **Map controls**: the mouse wheel zooms, dragging pans, and keys `1`/`2`/`3` switch views.

## A house on the map

Click a house to see its type, floors, rooms and basement. The card has these buttons:

- «Показати зблизька, як у грі» — an isometric close-up drawn with the game's tiles;
- «Подивитися всередину» (Look inside) — the same building floor by floor, with low walls or none;
- «Додати підвал чи бункер» — add a basement or bunker;
- «Перенести будинок в інше місце» — move the house;
- «Знести будинок» — demolish the house.

Clicking empty ground offers «Вирубати ділянку» (clear trees and bushes).

## Project = mod

All changes go into a project, which is a mod folder `<work>\mods\<name>` with `worlded-project.json`.

1. «Проєкт» → «Новий» (new) → a folder name in Latin letters.
2. «Назва для гри» is the name shown in the game's mod list.
3. Each placement can be shown on the map («Показати») or removed («Видалити»). Moved and demolished houses and cleared plots are listed below and can be undone too.

If Claude changes the project through MCP, the window picks the change up within seconds.

## Basements and bunkers

1. «Каталог» → «Підвали й бункери»: the game's 332 basements, with search, size filters, groups and sorting. «i» opens a large picture of the inside: switch floors, choose low walls, no walls, no near walls or all walls, zoom with the wheel and drag; it works the same for game houses, sets and buildings of mods. The card of a basement shows the floor size, rooms, depth and where the game already uses that basement.
2. «Розмістити на карті» → click where the stairs down should go.
3. The spot is checked at once:
   - **red**: blocked (another room or basement underground; water, a wall, a tree or furniture on the stairs; no map cell);
   - **yellow**: allowed, with a warning (for example a house above the underground part);
   - **green**: free.
4. «Додати в проєкт» adds the basement to the project; «Зблизька» shows a close-up.

**Entrance inside a house.** Click a house → «Додати підвал чи бункер» → pick a basement. A window shows the ground floor in three tabs: «Зверху» (top-down, game tiles and furniture), «Ізометрія» (isometric, no roof) and «Схема кімнат» (room outlines).

- Dots mark every possible stairs spot. Yellow is the best one: garage first, then hall and storage. Light green has warnings.
- Hover a dot to see the stairs and the basement outline underground; click it to select.
- «Поставити вхід тут» opens the usual check. «Найкраща точка» returns to the best spot, «Вибрати на карті» lets you pick on the map.

**Kits** («Комплекти: хата + бункер»): the game's detached houses with a garage that fit the chosen bunker, with the stairs inside.

**The game's houses** («Будинки гри»): 9102 buildings in 3114 kinds with descriptive names.

## Move, demolish, clear

These changes are a map mod that overrides the changed 256×256 cell. The game shows them in a new world and in places the player has not visited yet.

- **Move**: house card → move → click the new north-west corner → «Перенести сюди». The original stays until you press «Знести старий будинок».
- **Demolish**: house card → «Знести будинок» → «Знести». Rooms, roof and basement go, and grass takes their place.
- **Clear**: click empty ground → «Вирубати ділянку» → two corners (up to 512×512) → trees only, or trees, bushes and undergrowth → «Вирубати».

## Stashes, cars, zombie-free zones, start point

Click any place on the map: the card has «Додати сюди у свій мод» (add here to your mod).

- **Stash** — a wooden crate with the chosen kits (food, water, medicine, weapons, tools, light and fire, bags). «Генератор і бензин» puts a generator and two full petrol cans on the floor next to it.
- **Car** — a vanilla car of your choice, facing N/E/S/W, full tank, key in the glove box.
- **No zombies around** — a square of radius 5–100: zombies that walk in disappear.
- **Start the game here** — a new single-player game with the mod starts here (a server uses its own spawn points).

**Облаштувати бункер** (furnish the bunker; Project tab) does all at once: the start in the biggest room of the first real level (stairwells and elevator shafts are skipped), a stash in that room's corner and a zombie-free zone around the door. Underground the player gets a lit torch. Crates and cars are made once per world, the first time the place is loaded. The in-game check reports the crate and its item count, the car and the start point. All of it is `WorldEdExtras.lua` in the mod.

## Game zones: parking, zombie type, terrain

Project tab → «Game zones» → **+ Rectangle** or **+ Polygon** (also in the menu of a clicked place).

- **Rectangle:** click one corner, then the opposite one.
- **Polygon:** click the corners. Enter or a click on the first point finishes, Backspace removes the last corner, Esc cancels.
- Drag the corners of a finished shape. The panel says at once whether the zone can be there and what is in the way.

What it can be:

- **Parking.** Choose the cars and where they face. One place is 3×5 squares (north or south) or 5×3 (east or west); the rest is cut off. Not on buildings or water. About one place in 6–9 gets a car: the game and the sandbox settings decide the chance.
- **Zombie type.** Police, army, doctors, farm and the other types from the game's files.
- **Terrain.** Town, forest, farm, farmland, road: it decides what foraging finds. The game reads it in 8×8 squares, so the shape is aligned to them.

Zones of one kind cannot overlap, zones of different kinds can. They work in an old world too; cars and livestock appear where nobody has been yet.

## Spawn points

Project tab → «Spawn points» → **+ Spawn point**, then click the map (also in the menu of a clicked place).

- Choose the floor and who the point is for: everyone or certain professions.
- If furniture, water or a tree is on the square, the point moves to a free one next to it and the editor says so.
- A new game shows one more “town” named after your mod: choose it to start at your point.

## Doors, keys, containers, lights, obstacles

Project tab → «Objects» (the same buttons are in the menu of a clicked place).

- **Door.** Click a door on the map to lock it with a key or to open it, or hang a new one in an empty doorway. Several doors can share a key.
- **Key.** «+ Key to this door» next to the door in the list. The key goes into the container on the chosen square, or on the floor if there is none.
- **Container.** A new one or the one already on the map. Inside: sets of items, random loot from a list of the game (gun store, pharmacy, kitchen…) or nothing. Capacity and strength can be set.
- **Light.** Colour, radius up to 20 squares, always on or only with electricity. A visible lamp is optional.
- **Obstacle.** A barrier, a fence or another thing nobody can walk through.

The game makes all this once, the first time a player comes near, so it works in an existing world too. If the loot list is from another mod, that mod must be enabled as well: the editor warns about it.

## Check the project without the game

Project tab → **«Check the project»**. It changes nothing and lists what it found; «Show» goes to the place on the map.

- Is everything you added in a good place.
- Does every locked door have a key.
- Can every place and every room nearby be reached on foot: through doors, by stairs and over low fences, without windows or broken doors. Keys count.
- Does the game have all the tiles of your map cells.
- Which map mods on this computer share cells with yours.

The game's basements are not on the map before a world is made, so places underground are reported as not checked.

The menu of a clicked place has **«Can I walk here?»**: the editor draws the way from outdoors (upper floors dashed).

## Your own house, basement or bunker

“Project” → “My buildings” → “New house” or “New basement or bunker” opens the building editor.

- **Two views**: “As in the game” (from the side, with furniture) and “Plan” (from above), with the same tools.
- **Tools on the left**: select, rooms, walls and doors, stairs, furniture, floor, clean, roof and looks. Each has a key.
- **Walls** can be shown all, without the near ones, low or hidden (`H`).
- **Furniture**: click to select, drag to move, `R` turns, `Delete` removes. The editor can also furnish the rooms by their purpose.
- `Ctrl+Z` / `Ctrl+Y` step through every change.
- **A house joined with a basement or bunker** becomes one building and is edited as one; a separate basement is edited alone.
- “File…” saves to the library or to a file of the editor, BuildingEd (`.tbx`), TileZed (`.tmx`) or a basement of the game (`.pzby`). “Open a file…” reads the same formats.
- An unsaved building is remembered: if the window was closed, “My buildings” offers “Go on”.

## Roads, fences, car parks, ground and trees

- **Roads, tracks, fences, car parks and crossings** are drawn by points: a click adds one, `Backspace` takes the last away. Choose a ready look, width, pavement, street lamps, a bridge or a tunnel. A fence can have gates.
- **Ground, trees and things**: a brush paints the ground; trees, bushes, benches and other things are placed one by one.
- **Layers** hide parts of the map and lock them against accidental changes.

These changes rewrite 256×256 map cells; in an existing world they are seen only where the player has not been yet.

## New map, districts, a real place

- **New map**: empty ground, wilderness or a small town with streets, 256 to 2048 squares a side, beside the game's map or as a world of its own.
- **District**: click two corners of an area with roads, and houses of the game line the streets, facing them. A district is removed or made anew in one step.
- **Emergency camp** is one of the kinds of a district. The program draws barracks with a kitchen, a first-aid post, a staff office with stores and showers, adds tents, tables, lamps, a car park and a fence, and turns the gateway to the nearest street. It needs 72×60 free squares. Each building of the camp can be opened and changed; the whole camp is removed in one step.
- **Map of a real place** (OpenStreetMap): type the name of a town or village and the program brings all of it, by its administrative border. You can also set a square by hand. “Show what comes out” draws a picture and changes nothing in the mod.
  - **Houses** follow their outlines on the map, with flats, furniture, stairs, basements and loot by wealth. Switched off, similar houses of the game stand there instead.
  - **Straighten each quarter**: walls in the game run along two axes only, so every quarter is turned together with its streets. The town differs a little from the map in shape, but its houses stand square to the roads. The program finds itself how far to turn the ground: it tries several ways and weighs the houses that get straight against the ground that is pressed together. The summary says what share of the houses would have stood crooked and how many still do. A long workshop or warehouse that still slants is drawn as one building with its walls in steps where there is room for it.
  - **Compare with the satellite**: fields get their real colours, and woods, meadows, water and marshes appear where OpenStreetMap has none. When the pictures cannot be reached, the map is made without them and the program says so. Yards of blocks, shops and factories are paved where the pictures show no green; in green yards the asphalt lies along the walls and the rest stays lawn.
  - **Is there room**: the program says beforehand whether the town fits beside the game's map, in the place of a town of the game or only as a world of its own, how long it will take and how much disk it needs.
  - **Places missing from the map**: choose what it is and type the address, or click the house on the picture.
  - **Institutions compared**: after building, the notes say how many churches, schools, hospitals, petrol stations and other places the data has and how many of them stand on the map.
  - **Churches and petrol stations**: a church has a cross, a bigger one a turret too; a petrol station has a canopy, islands with pumps and a price board where there is room for them.
  - **Building again** after a small change takes the unchanged parts from the map made before and draws only the rest. After an update of the program itself the first building is a full one again.
  - **“Tour the town in the game”**: the program starts a test game, visits several places of the town by itself, checks stairs, items and zombies and shows a report. Your saves are not touched.
  - **A road and power line** to the game's world are laid by themselves: a highway to a town, a road to a village. The kind of road and the line can be changed or drawn by hand.
  - **Houses missing from OpenStreetMap** come from Microsoft's open data: in many villages the map has only a few buildings. In quarters that are drawn well the shapes, floors and uses stay from OpenStreetMap, and only the missing buildings from 25 m² are added: small houses, garages, sheds. Microsoft's pictures are sometimes a few metres aside, so the program first lays them on the drawn houses.
  - **Trees** stand where their crowns are seen from above (canopy heights by Meta and WRI), so gardens no longer turn into woods.
  - **Streets without asphalt**: in most villages OpenStreetMap does not say what a street is made of. The program then looks at the nearest streets that are described and, where there are none, at the size of the place: gravel in a village, asphalt in a big town. Tried on the described streets of two regions of Ukraine it is right in 84 to 89 of 100.
  - **Kitchen gardens** lie where the satellite sees ploughland between the houses: beds of different width with paths between them. The yard of a farm is gravel where buildings are seen from above.
  - **Garages** stand as rows of separate boxes where the map has land of garages or long narrow rows. The bare ground of building sites is gravel, not ploughland.
  - **Petrol stations** have pumps that fill a car, and there are **places for cars** in the yards of blocks of flats, by shops, farms, police and fire stations and by some of the houses.
  - **Shops, chemists, cafés and doctors** missing from OpenStreetMap come from Overture Maps when it is sure of them.
  - **Big buildings without a name**: a satellite map of the European Commission (GHSL) tells whether people live there. The program first tries it on the known buildings of the same town and ignores it where it is wrong.
  - **Floors**: a block of flats without them in the data gets as many as the blocks of similar years round it.
  - **Shape**: corner houses, horseshoes, arcs, rings and blocks round a yard keep their outline. A block of flats of such a shape is made of several straight houses side by side, because walls in the game run in two directions only; a school or a warehouse keeps the yard inside one building. A closed yard has a door from the building, and a building of more than 600 squares has a second way out.
  - **The last check**: the finished town is looked over once more, and houses that stand on a street, on rails, in the water or in one another are taken away. The notes say how it went.
  - **The tally**: how many buildings the data has and how many of them stand on the map. Only those smaller than the smallest house of the game, right on a street or grown together with a neighbour are left out.
  - **Make anew** takes fresh data and builds the same town at the same place. Your buildings, zones, roads and starting points stay. "Undo" brings back up to two earlier maps: older copies are removed, a town takes gigabytes. For a world that already exists it is another map: such a world has to be recreated.
  - **This place up close** draws only the place you are looking at on the map: up to three cells across, but sharp and within a minute.
  - **The view from above, as in the game** shows the finished map without starting the game.
  - The editor goes to the internet only with your consent and sends only the name and coordinates. Your own `.osm`, `.osm.pbf` or GeoJSON file works too. Data © OpenStreetMap contributors (ODbL), ESA WorldCover 2021 (CC BY 4.0), Sentinel-2 cloudless by EOX, Microsoft Global ML Building Footprints (ODbL), Overture Maps Foundation, Canopy height by Meta and World Resources Institute (CC BY 4.0) and GHSL, European Commission, JRC (CC BY 4.0): the credit is added to the mod by itself, keep it when you publish the map.

### Against the real town

The Project tab, under the description of the map. The town has to be made by this version: make an older one anew once.

- **Outlines** of the real buildings lie over the map, so a difference is seen at once.
- **The list of doubtful buildings**: the worst first. Click a row and the map goes to the building.
- **Correct a building**: click it or its outline. Choose its kind, floors, the side of the entrance, or say that there is no such building. The correction belongs to that building and stays when the town is made anew.
- **Rebuild a part of the town**: two clicks on the corners. Only the blocks of 1024×1024 squares it touches are made again, the rest of the map does not change.

## Zombies, room names, own tiles

- **Zombie density**: an area or a brush, 0–255 for each 8×8 block. New worlds only.
- **Room names** decide loot and zombies: rename the rooms of one house or of an area.
- **Own tiles**: a picture becomes a tile of the game with the properties you choose.
- **The in-game map** (`M`) shows new roads and houses: it is updated when the mod is saved.

## 3D models and light

- **3D model**: scenery, obstacle, container, door or an item to pick up, from the models of the game and of mods. Turn and scale it in the preview.
- **How light falls**: lamps of the game and yours, by day, in the evening or at night, with or without power; dark places are shown.

## Reference photos

Keep photos of a real house or street beside you while drawing: the “Photos” button is in the building editor, in the “Project” tab and in the menu of a place on the map.

- A photo belongs to a place, a building or the whole project. The window can be moved and resized; a click on the photo shows its real size.
- **Photos stay on this computer** (`temp\worlded-photos`) and never get into the mod. The hidden camera data is removed from the kept copy. A deleted photo is gone for good: undo does not bring it back.
- On the map of a real place there are links to Google Street View, Google Maps, Mapillary and OpenStreetMap, opened in the browser.
- To search free Mapillary pictures in the window, put a free key into the environment variable `PZWE_MAPILLARY_TOKEN`. A request is sent only when you press the button, with the coordinates of the place. The author and the licence (CC BY-SA 4.0) are kept with the picture.

## Buildings from other mods

«Каталог» → «З модів»:

1. Enter a mod folder or `.zip` and press «Відкрити», or pick one from the list. Steam subscriptions and Workshop downloads are found automatically.
2. «Подивитись» previews a building and «Поставити у свій мод» places it, the same way as moving a house. A building made of another mod's tiles says which mod: with that mod (for B42) on your computer it can be placed, and your mod then requires it; without it the button is off.
3. A B41 map mod also gets «Перевести карту в B42»: it converts the whole map into a new mod `<work>\mods\<id>_B42`.

**Furniture and tiles of mods.** When a mod has tiles of its own (furniture, floors, walls), the windows for furniture and floors have a list of sources: the game or that mod. A thing is put whole, on the map or in a drawn house, even when it takes several squares. Your mod gets the `require=` line by itself, so the player needs that mod too. If it was only downloaded by the editor and there is no Steam subscription, the editor reminds you. The Workshop library finds such mods: switch it to furniture and tiles.

**Buildings that wait for tiles.** Maps of other people are often made of tiles from yet other mods. When these are missing, the page of the mod says how many buildings wait and where the tiles are:

- **An old (B41) mod on this computer has them.** The B42 game does not see such a mod. «Підготувати плитки» makes a new mod `mods\<name>_Tiles` out of it, with the tiles only: no old Lua, items or maps.
- **The Workshop has the mod.** The program reads the required items on the page of the map and shows their names and sizes. «Завантажити й підготувати плитки» downloads what is ticked (needs SteamCMD).

Then the buildings can be placed. «Install to game» puts the mod with the tiles next to yours: enable both. A server and every player need it too. The tiles belong to their authors: do not publish that mod in the Workshop.

## Steam Workshop library

«З модів» → «Бібліотека Steam Workshop…» (needs SteamCMD).

1. Choose the top 20, 50, 100, 200 or 500 map mods, or all of them. Each row shows the size and a state:
   - «нове» — new;
   - «скачано» — downloaded;
   - «є оновлення» — update available;
   - «підписка Steam» — you are subscribed in Steam;
   - «видалено» — removed from the Workshop.
2. Hover a preview to enlarge it. «Інфо» shows the description and pictures; «Steam ↗» opens the Workshop page.
3. Tick items, or use «Позначити всі нові» / «Позначити всі оновлення», then «Скачати» (download). SteamCMD runs with an anonymous login.

Items already downloaded are never downloaded twice. Each downloaded mod opens in the building library at once.

## Save and play

1. «Проєкт» → «Зберегти мод». A project with a red (blocked) placement is not saved.
2. Copy `<work>\mods\<name>` to `%USERPROFILE%\Zomboid\mods` or publish it to the Workshop. Enable it and start a new world. For a world already played use «Install to game» and «Add to this world» in the program.
3. Before publishing a mod with moved houses, remove the `*.source` files from its map folder.

«Перевірити в грі» (check in game) launches the game itself, with a throw-away profile in `temp\runs`; your own profile is not touched.

«Встановити в гру» (install into the game) saves the mod and copies it into `%USERPROFILE%\Zomboid\mods\<mod id>` (plus Bunker Lift for deep bunkers); an older copy is backed up first (the three newest are kept), and it stays in place when the game holds its files or the disk is full. Then in the game: Mods → enable it → start a **new** world (for moved or demolished houses pick the mod's map above Muldraugh, KY).

If you already have worlds with this mod, the program shows at once what the changes mean for each of them:
- nobody has been there yet: the changes just appear, nothing to do;
- the place has been visited: "Refresh the places seen" lets the game make them anew, the rest of the world stays;
- the world does not see the map of the mod yet: "Add to this world" (see below);
- a new world is needed (a separate map, a town in place of a town of the game): "Make the world anew". The program asks twice and erases nothing: the old world is put away in `%USERPROFILE%\Zomboid\worlded-old-worlds`.

**Adding a town or other map changes to a world already played.** A single player's world keeps the list of its maps from the day it was made, so switching the mod on is not enough: the game does not show the new map. After "Install into the game" press "Add to a world already played…" and pick the world. The program switches the mod on in it, writes the map in and lets the game make again only those visited places where something new appears. What was built there will be gone; the rest of the world and the characters stay. A copy of the changed files is kept in `worlded-old-worlds`. The game must be closed. Such a world has no zones (cattle, animal paths, parking, richer and poorer loot): the game reads them only when a world is made. For a server the map goes into its settings, the line `Map=`.

## Command line

Every action of the window is a command too. The answer is JSON; long work shows its progress and `Ctrl+C` stops it.

```
PzWorldEditor.exe do                                   the list of the actions
PzWorldEditor.exe do help district_put                 one action with its parameters
PzWorldEditor.exe do projects
PzWorldEditor.exe do district_put mod_id=MyMap "rect=[10500, 16900, 110, 95]" use=camp
PzWorldEditor.exe do line_add @line.json               all parameters from a file
```

From source: `.venv\Scripts\python.exe -I PzWorldEditor.py do …`. Exit codes: 0 done, 1 failed (the reason is in stderr), 2 a wrong command. `--lang en` gives English messages. A world cannot be made anew this way: the window asks twice for that.

## Troubleshooting

| Message | Fix |
|---|---|
| `PZWorldEd.exe not found` | Put PZ Mapping Tools in `<work>\tools\PZ_Mapping_Tools` or set `PZWE_EDITOR_ROOT`. |
| `no Tiles folder`, empty pictures | Run the installer again (Start menu, «Встановлення й видалення») or press «Підготувати» in the window. |
| `outside the writable folders` / `inside a protected folder` | Writes go only to `mods`, `projects` and `temp` of the work folder; check `PZWE_ZOMBOID_ROOT`. |
| «Немає SteamCMD» (no SteamCMD) | Install SteamCMD into `<work>\tools\steamcmd` or set `PZWE_STEAMCMD`. |
| A basement is missing in game | Check that the mod is on. If the world is older than the mod, press «Install to game» and «Add to this world». |
