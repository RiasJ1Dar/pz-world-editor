# PZ World Editor

**Українська** · [English](#english)

Редактор світу для **Project Zomboid (Build 42)** у Windows. У ньому можна ставити на карту підвали й бункери, переносити, зносити й розчищати будинки, брати будівлі з чужих карт-модів, а результат зберігати звичайним модом. Він працює двома способами:

- **вікно для людини**: карта всього світу, каталоги, перевірки місця, проєкти;
- **MCP-сервер `worlded`** для Claude чи іншого ШІ-клієнта. Кнопки вікна й MCP-інструменти `editor_*` викликають ті самі функції, тож Claude і людина працюють з одним проєктом.

Файли гри редактор лише читає. Пише він тільки в робочу теку і перед кожною зміною робить резервну копію.

![Карта світу у вікні редактора](docs/images/01-map.jpg)

**Детальна інструкція з користування — [docs/USAGE.md](docs/USAGE.md).**

### Що вміє

- **Карта всього світу** з файлів гри у трьох виглядах: місцевість, типи будівель (житло, магазини, поліція, медицина…) з легендою та 3D з поверхами будинків. Клік по будинку показує тип, поверхи, кімнати й підвал.
- **Підвали й бункери** (Basements API гри): каталог усіх 332 підвалів гри з описовими назвами українською й англійською, розміром, глибиною та мініатюрою. Місце для сходів програма перевіряє за лотами гри: чи не заважають чужі кімнати, підвали, вода, стіни, дерева, меблі чи дорога. Результат — мод `Basements.lua`, а клітинок карти він не змінює.
- **Вхід у підвал на вигляді будинку.** Будинок показано зверху й в ізометрії, як у грі, з усіма точками, де можуть стати сходи вниз. Найкраща точка (гараж, хол, комора) позначена жовтим. Наведення показує сходи й контур підвалу під землею.
- **Комплекти «хата + бункер»**: окремі будинки гри з гаражем, під які пасує вибраний бункер, зі сходами всередині.
- **Будинки гри**: 9102 будівлі карти, зведені в 3114 видів з назвами й описом.
- **Перенесення будинку** на нове місце, **знесення** будинку й **вирубка** ділянки. Результат — мод карти, що перекриває клітинку 256×256. Кожну зміну можна скасувати.
- **Будівлі з чужих модів**: карта-мод (тека чи `.zip`, лоти B41 або B42) відкривається в бібліотеку, і її будівлі можна поставити у свій мод.
- **Бібліотека Steam Workshop**: топ-20/50/100/200/500 або всі карти Workshop з розмірами, прев'ю й описом. Їх можна позначити галочками й завантажити через SteamCMD (анонімно). Повторно вже скачане не завантажується, а нові версії позначаються «є оновлення».
- **Конвертер карт B41 → B42**: увесь мод карти переводиться в новий мод з клітинками 256×256 і тими самими координатами.
- **Перевірка в грі** (необов'язково): тимчасовий світ із модом, гравець біля сходів.
- **87 MCP-інструментів**: читання й правка файлів WorldEd (`.pzw`), BuildingEd (`.tbx`), TileZed (`.tmx`), скомпільованих лотів, малюнки карти й будівель та все, що вміє вікно.

| Вхід у підвал: вигляд зверху | Вхід у підвал: ізометрія |
|---|---|
| ![Точки входу на вигляді зверху](docs/images/06-entrance-top.png) | ![Точки входу в ізометрії](docs/images/07-entrance-iso.png) |
| **Типи будівель** | **3D** |
| ![Будівлі за призначенням](docs/images/02-types.png) | ![3D-вигляд](docs/images/03-3d.png) |
| **Бібліотека Steam Workshop** | **Проєкт = мод** |
| ![Бібліотека Workshop](docs/images/09-workshop.png) | ![Проєкт](docs/images/05-project.png) |

Мапа, тайли й спрайти на знімках — з гри Project Zomboid (© The Indie Stone). Програма бере їх з вашої встановленої гри і з собою не поширює.

### Як це влаштовано

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img alt="Архітектура редактора світу" src="docs/images/architecture-light.svg">
</picture>

Інтерактивна версія схеми з поясненнями й посиланнями на код — [docs/architecture.html](docs/architecture.html) (завантажте файл і відкрийте в браузері).

### Що потрібно

| Що | Навіщо | Де взяти |
|---|---|---|
| Windows 10/11 | — | — |
| Project Zomboid **Build 42** (перевірено на 42.23) | карта, тайли, лоти, каталог підвалів | Steam |
| Python **3.11+** (перевірено на 3.14) | сама програма | [python.org](https://www.python.org/downloads/) |
| **PZ Mapping Tools** (Unjammer, реліз 43.00B261205) | читання й компіляція лотів: перевірки місця, перенесення будинків, конвертер | [GitHub](https://github.com/Unjammer/PZ_Mapping_Tools/releases) |
| Microsoft Edge | вікно програми (без Edge відкриється звичайний браузер) | є у Windows |
| SteamCMD (необов'язково) | лише для бібліотеки Workshop | [Valve](https://developer.valvesoftware.com/wiki/SteamCMD) |

### Встановлення

1. Створіть робочу теку, наприклад `D:\PZWork`. Програма пише лише в її підтеки `mods`, `projects` і `temp`.
2. Склонуйте репозиторій у `D:\PZWork\apps\pz-world-editor` (тоді `D:\PZWork` стане робочою текою сама):
   ```powershell
   git clone https://github.com/RiasJ1Dar/pz-world-editor.git D:\PZWork\apps\pz-world-editor
   ```
3. Розпакуйте PZ Mapping Tools у `D:\PZWork\tools\PZ_Mapping_Tools` (там має бути `bin\PZWorldEd.exe`).
4. Запустіть `setup.cmd`: він створить `.venv` і поставить пакети з `requirements.txt`.
5. Зберіть аркуші тайлів з текстур гри (≈550 МБ, кілька хвилин; потрібні для малюнків і для редакторів набору):
   ```powershell
   cd D:\PZWork\apps\pz-world-editor
   .venv\Scripts\python.exe -X utf8 -m pzwe.tilesheets D:\PZWork\tools\PZ_Tiles
   ```
   Потім у `D:\PZWork\tools\PZ_Mapping_Tools\settings\PZTools.ini`, розділ `[Paths]`, мають бути рядки:
   ```ini
   [Paths]
   ProjectZomboidDirectory=C:/Program Files (x86)/Steam/steamapps/common/ProjectZomboid
   TilesDirectory=D:/PZWork/tools/PZ_Tiles
   ```
6. Запустіть `WorldEditor.cmd`. Відкриється вікно з картою.

#### Налаштування

Шляхи програма визначає сама. Якщо щось лежить в іншому місці, задайте змінні середовища:

| Змінна | Типово |
|---|---|
| `PZWE_ZOMBOID_ROOT` — робоча тека | тека над `apps\`, якщо програма лежить у `<тека>\apps\…`, інакше `%USERPROFILE%\PZWorldEditor` |
| `PZWE_GAME_DIR` — гра | `C:\Program Files (x86)\Steam\steamapps\common\ProjectZomboid` |
| `PZWE_EDITOR_ROOT` — PZ Mapping Tools | `<робоча тека>\tools\PZ_Mapping_Tools` |
| `PZWE_PLAYER_PROFILE` — профіль гравця (лише читання) | `%USERPROFILE%\Zomboid` |
| `PZWE_STEAMCMD` — SteamCMD | `<робоча тека>\tools\steamcmd\steamcmd.exe` або `steamcmd` з PATH |
| `PZWE_WRITE_ROOTS` — куди можна писати | `mods`, `projects`, `temp\runs`, `temp\worlded-imports` робочої теки |
| `PZWE_PROTECTED` — додаткові заборонені теки (через `;`) | — |

#### MCP для Claude

Claude Code:
```powershell
claude mcp add worlded -- D:\PZWork\apps\pz-world-editor\.venv\Scripts\python.exe -I D:\PZWork\apps\pz-world-editor\server.py
```
Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "worlded": {
      "command": "D:\\PZWork\\apps\\pz-world-editor\\.venv\\Scripts\\python.exe",
      "args": ["-I", "D:\\PZWork\\apps\\pz-world-editor\\server.py"]
    }
  }
}
```
Почніть з `worlded_status`. Повний перелік інструментів і технічні подробиці — у [docs/NOTES.md](docs/NOTES.md).

### Безпека

- **Гра, теки Steam Workshop і профіль гравця лише читаються**: запис туди заборонено навіть через переходи (junction).
- **Писати можна тільки в робочу теку** (`mods`, `projects`, `temp`). Перед кожною зміною файл копіюється (`.worlded-mcp-backup`, для модів — `temp\worlded-backups`), а копії можна відновити (`backups_list`, `backup_restore`).
- **Мережа** потрібна лише бібліотеці Workshop: відкриті сторінки Steam Workshop, відкритий виклик `GetPublishedFileDetails` (без ключа) і SteamCMD з анонімним входом.

### Обмеження

- **Підвали з'являються лише в новому світі.** Гра розставляє їх, коли створює світ.
- **Перенесені й знесені будинки видно там, де гравець ще не був**, бо це мод карти, який перекриває клітинку.
- **Конвертер B41 → B42 перевірено на компіляції й малюнках, у грі — ще ні.** Lua-код старих модів він не переписує.
- **Будівлі з власних тайлів чужого мода поки не ставляться.**
- **Кнопка «Перевірити в грі»** використовує окремий інструмент автора `pzmod`, якого в цьому репозиторії немає. Без нього кнопка повідомить, що інструмент не знайдено. Все інше працює.
- Неофіційний інструмент, не пов'язаний з The Indie Stone.

### Перевірка

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest tests.test_core
.venv\Scripts\python.exe -I -X utf8 selftest.py
```
Частина тестів пропускається, якщо немає гри чи PZ Mapping Tools.

### Ліцензія

[MIT](LICENSE). Гра Project Zomboid і її файли належать The Indie Stone. PZ Mapping Tools, SteamCMD і Edge — окремі програми зі своїми ліцензіями, у репозиторій вони не входять.

---

## English

**World editor for Project Zomboid (Build 42)** on Windows. It places basements and bunkers, moves, demolishes and clears houses, takes buildings from other map mods, and saves the result as an ordinary mod. Two ways to use it:

- **a window for people**: the whole world map, catalogs, spot checks, projects (the UI is in Ukrainian; building names also exist in English);
- **the MCP server `worlded`** for Claude or another AI client. Window buttons and the `editor_*` MCP tools call the same functions, so Claude and a person work on the same project.

The game's files are only read. Writes go only to the work folder, and every change is backed up first.

**Usage guide (in English): [docs/USAGE.en.md](docs/USAGE.en.md).** Architecture diagram: see above, or open [docs/architecture.html](docs/architecture.html) for the interactive version.

### Features

- **World map** from the game's own files in three views: terrain, building types with a legend, and 3D with floors. Click a house to see its type, floors, rooms and basement.
- **Basements and bunkers** (the game's Basements API): all 332 of the game's basements with descriptive names, size, depth and a thumbnail. The stairs spot is checked against the game's lots: other rooms, basements, water, walls, trees, furniture or a road in the way. The result is a `Basements.lua` mod that does not touch map cells.
- **Basement entrance on the house view.** The house is shown top-down and isometric, as in the game, with every point where the stairs can go. The best point (garage, hall, storage) is yellow.
- **House + bunker kits**; **the game's houses** (9102 buildings in 3114 kinds).
- **Moving, demolishing and clearing** houses and plots: a map mod that overrides one 256×256 cell. Each change can be undone.
- **Buildings from other map mods** (folder or `.zip`, B41 or B42 lots).
- **Steam Workshop library**: top 20/50/100/200/500 or all map mods with size, previews and description; downloads through SteamCMD (anonymous), duplicate protection and update detection.
- **B41 → B42 map converter**.
- **In-game check** (optional, needs the author's separate `pzmod` tool, not included).
- **87 MCP tools**, including WorldEd `.pzw`, BuildingEd `.tbx`, TileZed `.tmx` and compiled lots.

### Requirements and setup

Windows 10/11, Project Zomboid Build 42 (tested on 42.23), Python 3.11+, [PZ Mapping Tools](https://github.com/Unjammer/PZ_Mapping_Tools/releases) by Unjammer (43.00B261205) in `<work>\tools\PZ_Mapping_Tools`, Microsoft Edge; SteamCMD only for the Workshop library.

1. Clone into `<work>\apps\pz-world-editor` (then `<work>` is the work folder).
2. Unpack PZ Mapping Tools into `<work>\tools\PZ_Mapping_Tools`.
3. Run `setup.cmd`.
4. Build the tile sheets from the game's texture packs (about 550 MB): `.venv\Scripts\python.exe -X utf8 -m pzwe.tilesheets <work>\tools\PZ_Tiles`, and set `TilesDirectory=<work>/tools/PZ_Tiles` and `ProjectZomboidDirectory=<game>` under `[Paths]` in `<work>\tools\PZ_Mapping_Tools\settings\PZTools.ini`.
5. Run `WorldEditor.cmd`.

Paths can be overridden with `PZWE_ZOMBOID_ROOT`, `PZWE_GAME_DIR`, `PZWE_EDITOR_ROOT`, `PZWE_PLAYER_PROFILE`, `PZWE_STEAMCMD`, `PZWE_WRITE_ROOTS` and `PZWE_PROTECTED` (see the table above). MCP registration: `claude mcp add worlded -- <path>\.venv\Scripts\python.exe -I <path>\server.py`.

### Limits

Basements appear only in new worlds. Moved or demolished houses show where the player has not been yet. The B41 → B42 converter is checked by compiling and rendering, not yet in game. Buildings that use a mod's own tiles cannot be placed yet. This is an unofficial tool, not affiliated with The Indie Stone.

### License

[MIT](LICENSE). Project Zomboid and its files belong to The Indie Stone; map tiles and sprites in the screenshots come from the game and are not distributed with this program.
