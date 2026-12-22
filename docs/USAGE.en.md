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

1. «Каталог» → «Підвали й бункери»: the game's 332 basements, with search, size filters, groups and sorting. «i» shows the floor size, rooms, depth and where the game already uses that basement.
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
- **Clear**: click empty ground → «Вирубати ділянку» → two corners (up to 200×200) → trees only, or trees, bushes and undergrowth → «Вирубати».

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

Zones of one kind cannot overlap, zones of different kinds can. They work only in a **new world**.

## Buildings from other mods

«Каталог» → «З модів»:

1. Enter a mod folder or `.zip` and press «Відкрити», or pick one from the list. Steam subscriptions and Workshop downloads are found automatically.
2. «Подивитись» previews a building and «Поставити у свій мод» places it, the same way as moving a house.
3. A B41 map mod also gets «Перевести карту в B42»: it converts the whole map into a new mod `<work>\mods\<id>_B42`.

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
2. Copy `<work>\mods\<name>` to `%USERPROFILE%\Zomboid\mods` or publish it to the Workshop. Enable it and **start a new world**: the game places basements only when it creates a world.
3. Before publishing a mod with moved houses, remove the `*.source` files from its map folder.

«Перевірити в грі» (check in game) launches the game itself, with a throw-away profile in `temp\runs`; your own profile is not touched.

«Встановити в гру» (install into the game) saves the mod and copies it into `%USERPROFILE%\Zomboid\mods\<mod id>` (plus Bunker Lift for deep bunkers); an older copy is backed up first. Then in the game: Mods → enable it → start a **new** world (for moved or demolished houses pick the mod's map above Muldraugh, KY).

## Troubleshooting

| Message | Fix |
|---|---|
| `PZWorldEd.exe not found` | Put PZ Mapping Tools in `<work>\tools\PZ_Mapping_Tools` or set `PZWE_EDITOR_ROOT`. |
| `no Tiles folder`, empty pictures | Run the installer again (Start menu, «Встановлення й видалення») or press «Підготувати» in the window. |
| `outside the writable folders` / `inside a protected folder` | Writes go only to `mods`, `projects` and `temp` of the work folder; check `PZWE_ZOMBOID_ROOT`. |
| «Немає SteamCMD» (no SteamCMD) | Install SteamCMD into `<work>\tools\steamcmd` or set `PZWE_STEAMCMD`. |
| A basement is missing in game | Basements appear only in a new world. |
