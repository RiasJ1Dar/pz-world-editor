# PZ World Editor

**Українська** · [English](#english)

> **Редактор світу тепер живе в конфігураторі сервера** [PZ Server Studio](https://github.com/RiasJ1Dar/pz-server-studio): там він відкривається у вкладці «Світ» і оновлюється разом із конфігуратором. Тут лежить його код. Починаючи з 0.5.2, готовий exe виходить лише в релізах PZ Server Studio, а останній окремий `PzWorldEditor.exe` — [0.5.1](https://github.com/RiasJ1Dar/pz-world-editor/releases/tag/v0.5.1).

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
- **Схованки, машини, зони без зомбі, старт гри**: ящик з припасами (їжа, вода, ліки, зброя, інструменти, генератор), машина з ключем і повним баком, місце без зомбі, нова гра у своєму бункері. «Облаштувати бункер» робить усе одразу.
- **Зони гри**: намалюйте паркінг з машинами, тип зомбі (поліція, армія, ферма…) чи природну зону (ліс, місто, ферма) прямокутником або багатокутником.
- **«Встановити в гру»**: одна кнопка зберігає мод і кладе його в гру (`%USERPROFILE%\Zomboid\mods`), разом з Bunker Lift, якщо бункер глибокий. Стару копію в грі програма зберігає в резерв, а потім показує, що увімкнути в меню «Моди».
- **92 MCP-інструменти**: читання й правка файлів WorldEd (`.pzw`), BuildingEd (`.tbx`), TileZed (`.tmx`), скомпільованих лотів, малюнки карти й будівель та все, що вміє вікно.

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

Інтерфейс вікна — українською або англійською (кнопка мови вгорі). Редактор можна вбудувати в іншу програму: режим `--embedded` з токеном, сторінка через проксі й повідомлення між вікнами. Домовленість і готовий код для хоста (C#, JS) — [docs/INTEGRATION.md](docs/INTEGRATION.md). Так його вбудовує конфігуратор сервера PZ Server Studio.

### Встановлення (для гравця)

Потрібні лише Windows 10/11 і Project Zomboid **Build 42** зі Steam (перевірено на 42.23). Розбиратися в модингу не треба.

1. Завантажте **`PzWorldEditor.exe`** з [Releases](https://github.com/RiasJ1Dar/pz-world-editor/releases/latest).
2. Запустіть його й натисніть **«Встановити»**. Більше нічого вибирати не треба (теку встановлення можна змінити, якщо хочете). Програма сама:
   - знаходить гру в бібліотеках Steam;
   - завантажує PZ Mapping Tools з їхнього [GitHub](https://github.com/Unjammer/PZ_Mapping_Tools/releases) (≈37 МБ);
   - збирає тайли з файлів вашої гри (≈550 МБ, 1–4 хв);
   - створює ярлики на робочому столі й у меню «Пуск»;
   - відкриває редактор.
3. Далі запускайте **«Редактор світу»** ярликом. Встановлення й видалення — ярлик «Встановлення й видалення» в меню «Пуск». Під час видалення ваші моди (`mods`) і проєкти лишаються.

Права адміністратора не потрібні. Типова тека — `%USERPROFILE%\PZWorldEditor`, у ній лежать `mods`, `projects`, `tools`, `temp`.

| Додатково | Навіщо |
|---|---|
| Microsoft Edge (є у Windows) | вікно програми (без Edge відкриється звичайний браузер) |
| [SteamCMD](https://developer.valvesoftware.com/wiki/SteamCMD) (необов'язково) | лише для бібліотеки Workshop |

### З вихідного коду (для розробників)

Python **3.11+** (перевірено на 3.14).

1. Склонуйте репозиторій у `<тека>\apps\pz-world-editor`, тоді `<тека>` стане робочою текою:
   ```powershell
   git clone https://github.com/RiasJ1Dar/pz-world-editor.git D:\PZWork\apps\pz-world-editor
   ```
2. Запустіть `setup.cmd`: він створить `.venv` і поставить пакети з `requirements.txt`.
3. Запустіть `WorldEditor.cmd`. Якщо PZ Mapping Tools і тайлів ще немає, вікно запропонує «Підготувати» й зробить те саме, що інсталятор. З консолі це `.venv\Scripts\python.exe -X utf8 PzWorldEditor.py --setup`.
4. Зібрати `PzWorldEditor.exe` (PyInstaller): `build_exe\build.cmd`, результат буде в `dist\`.

#### Налаштування

Шляхи програма визначає сама. Якщо щось лежить в іншому місці, задайте змінні середовища:

| Змінна | Типово |
|---|---|
| `PZWE_ZOMBOID_ROOT` — робоча тека | тека встановленого `PzWorldEditor.exe`; з вихідного коду — тека над `apps\`, інакше `%USERPROFILE%\PZWorldEditor` |
| `PZWE_GAME_DIR` — гра | знаходиться в бібліотеках Steam |
| `PZWE_TILES` — тайли | `<робоча тека>\tools\PZ_Tiles` (або `TilesDirectory` з `PZTools.ini`) |
| `PZWE_NO_UPDATE_CHECK=1` | не питати GitHub про нову версію (типово раз на запуск питає й лише показує посилання, нічого не завантажує) |
| `PZWE_EDITOR_ROOT` — PZ Mapping Tools | `<робоча тека>\tools\PZ_Mapping_Tools` |
| `PZWE_PLAYER_PROFILE` — профіль гравця (лише читання) | `%USERPROFILE%\Zomboid` |
| `PZWE_STEAMCMD` — SteamCMD | `<робоча тека>\tools\steamcmd\steamcmd.exe` або `steamcmd` з PATH |
| `PZWE_WRITE_ROOTS` — куди можна писати | `mods`, `projects`, `temp\runs`, `temp\worlded-imports` робочої теки |
| `PZWE_PROTECTED` — додаткові заборонені теки (через `;`) | — |

#### MCP для Claude

Claude Code (встановлений exe):
```powershell
claude mcp add worlded -s user -- "%USERPROFILE%\PZWorldEditor\PzWorldEditor.exe" --mcp
```
Claude Desktop (`%APPDATA%\Claude\claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "worlded": {
      "command": "C:\\Users\\<ви>\\PZWorldEditor\\PzWorldEditor.exe",
      "args": ["--mcp"]
    }
  }
}
```
З вихідного коду замість exe: `.venv\Scripts\python.exe -I <тека>\server.py`.
Почніть з `worlded_status`. Повний перелік інструментів і технічні подробиці — у [docs/NOTES.md](docs/NOTES.md).

### Безпека

- **Гра, теки Steam Workshop і профіль гравця лише читаються**: запис туди заборонено навіть через переходи (junction). Єдиний виняток — кнопка «Встановити в гру»: вона пише лише в `Zomboid\mods\<id мода>` (і `Zomboid\mods\BunkerLift`), а стару копію спершу зберігає в `temp\worlded-backups\game-mods`.
- **Писати можна тільки в робочу теку** (`mods`, `projects`, `temp`). Перед кожною зміною файл копіюється (`.worlded-mcp-backup`, для модів — `temp\worlded-backups`), а копії можна відновити (`backups_list`, `backup_restore`).
- **Мережа** потрібна лише бібліотеці Workshop: відкриті сторінки Steam Workshop, відкритий виклик `GetPublishedFileDetails` (без ключа) і SteamCMD з анонімним входом.

### Обмеження

- **Підвали з'являються лише в новому світі.** Гра розставляє їх, коли створює світ.
- **Перенесені й знесені будинки видно там, де гравець ще не був**, бо це мод карти, який перекриває клітинку.
- **Конвертер B41 → B42 перевірено на компіляції й малюнках, у грі — ще ні.** Lua-код старих модів він не переписує.
- **Будівлі з власних тайлів чужого мода поки не ставляться.**
- **«Перевірити в грі»** запускає гру з тимчасовим профілем у `temp\runs`, без Steam-оверлею. Ваш профіль `%USERPROFILE%\Zomboid` не змінюється.
- Неофіційний інструмент, не пов'язаний з The Indie Stone.

### Перевірка

```powershell
.venv\Scripts\python.exe -I -X utf8 -m unittest discover -s tests
.venv\Scripts\python.exe -I -X utf8 selftest.py
```
Частина тестів пропускається, якщо немає гри чи PZ Mapping Tools.

### Ліцензія

[MIT](LICENSE). Гра Project Zomboid і її файли належать The Indie Stone. PZ Mapping Tools (GPL-2.0, Unjammer), SteamCMD і Edge — окремі програми зі своїми ліцензіями. Ні в репозиторій, ні в `PzWorldEditor.exe` вони не входять: PZ Mapping Tools інсталятор завантажує з їхнього офіційного випуску на GitHub.

---

## English

> **The world editor now lives inside the server configurator** [PZ Server Studio](https://github.com/RiasJ1Dar/pz-server-studio): it opens in the "World" tab and is updated with the configurator. This repository holds its code. From 0.5.2 on, the built exe ships only in PZ Server Studio releases; the last standalone `PzWorldEditor.exe` is [0.5.1](https://github.com/RiasJ1Dar/pz-world-editor/releases/tag/v0.5.1).

**World editor for Project Zomboid (Build 42)** on Windows. It places basements and bunkers, moves, demolishes and clears houses, takes buildings from other map mods, and saves the result as an ordinary mod. Two ways to use it:

- **a window for people**: the whole world map, catalogs, spot checks, projects (the UI is in Ukrainian or English: the language button is in the top bar);
- **the MCP server `worlded`** for Claude or another AI client. Window buttons and the `editor_*` MCP tools call the same functions, so Claude and a person work on the same project.

The game's files are only read. Writes go only to the work folder, and every change is backed up first.

**Usage guide (in English): [docs/USAGE.en.md](docs/USAGE.en.md).** Architecture diagram: see above, or open [docs/architecture.html](docs/architecture.html) for the interactive version.

Another program can embed the editor (`--embedded` with a token, the page behind the host's proxy, `postMessage` between the windows). The contract and ready host code in C# and JS are in [docs/INTEGRATION.md](docs/INTEGRATION.md) (in Ukrainian); the PZ Server Studio configurator embeds it this way.

### Features

- **World map** from the game's own files in three views: terrain, building types with a legend, and 3D with floors. Click a house to see its type, floors, rooms and basement.
- **Basements and bunkers** (the game's Basements API): all 332 of the game's basements with descriptive names, size, depth and a thumbnail. The stairs spot is checked against the game's lots: other rooms, basements, water, walls, trees, furniture or a road in the way. The result is a `Basements.lua` mod that does not touch map cells.
- **Basement entrance on the house view.** The house is shown top-down and isometric, as in the game, with every point where the stairs can go. The best point (garage, hall, storage) is yellow.
- **House + bunker kits**; **the game's houses** (9102 buildings in 3114 kinds).
- **Moving, demolishing and clearing** houses and plots: a map mod that overrides one 256×256 cell. Each change can be undone.
- **Buildings from other map mods** (folder or `.zip`, B41 or B42 lots).
- **Steam Workshop library**: top 20/50/100/200/500 or all map mods with size, previews and description; downloads through SteamCMD (anonymous), duplicate protection and update detection.
- **B41 → B42 map converter**.
- **In-game check** (optional): a throw-away game profile, your own profile is not touched.
- **Stashes, cars, zombie-free zones, start point**: a crate of supplies, a car with its key and a full tank, a zone without zombies, a new game that starts in your bunker; «Облаштувати бункер» (furnish) does all at once.
- **Game zones**: draw parking with cars, a zombie type (police, army, farm…) or a terrain zone (forest, town, farm) as a rectangle or a polygon.
- **«Встановити в гру» (install into the game)**: saves the mod and copies it into `%USERPROFILE%\Zomboid\mods` (with Bunker Lift for deep bunkers), backing up an older copy, then says what to enable.
- **92 MCP tools**, including WorldEd `.pzw`, BuildingEd `.tbx`, TileZed `.tmx` and compiled lots.

### Install (for players)

You need only Windows 10/11 and Project Zomboid **Build 42** from Steam (tested on 42.23). No modding knowledge needed.

1. Download **`PzWorldEditor.exe`** from [Releases](https://github.com/RiasJ1Dar/pz-world-editor/releases/latest).
2. Run it and press **«Встановити»** (Install). Nothing else to choose (you may change the install folder). It finds the game in your Steam libraries, downloads PZ Mapping Tools from their [GitHub releases](https://github.com/Unjammer/PZ_Mapping_Tools/releases), builds the tiles from your game's files (about 550 MB, 1–4 min), makes Desktop and Start menu shortcuts and opens the editor.
3. Start it from the **«Редактор світу»** shortcut later. Removing it keeps your `mods` and `projects`.

No admin rights. Default folder: `%USERPROFILE%\PZWorldEditor`.

**From source:** Python 3.11+; clone into `<work>\apps\pz-world-editor`, run `setup.cmd`, then `WorldEditor.cmd` (the window offers the same one-click preparation). Build the exe with `build_exe\build.cmd`.

Paths can be overridden with `PZWE_ZOMBOID_ROOT`, `PZWE_GAME_DIR`, `PZWE_TILES`, `PZWE_EDITOR_ROOT`, `PZWE_PLAYER_PROFILE`, `PZWE_STEAMCMD`, `PZWE_WRITE_ROOTS` and `PZWE_PROTECTED` (see the table above); `PZWE_NO_UPDATE_CHECK=1` turns off the once-per-run question to GitHub about a newer version (it only shows a link). MCP: `claude mcp add worlded -s user -- "<folder>\PzWorldEditor.exe" --mcp`.

### Limits

Basements appear only in new worlds. Moved or demolished houses show where the player has not been yet. The B41 → B42 converter is checked by compiling and rendering, not yet in game. Buildings that use a mod's own tiles cannot be placed yet. This is an unofficial tool, not affiliated with The Indie Stone.

### License

[MIT](LICENSE). Project Zomboid and its files belong to The Indie Stone; map tiles and sprites in the screenshots come from the game and are not distributed with this program.
