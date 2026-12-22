"""English for the editor's messages, applied at the HTTP boundary (pzwe/app.py) when the page asks for English
(header X-PZWE-Lang: en). The modules keep writing Ukrainian, so MCP answers and the golden tests do not change.

How a string is translated (first rule that applies):
1. an exact phrase (WORDS);
2. a message template (MESSAGES, «{}» = a value; the values are translated too, e.g. town names);
3. lists joined with «; » or «, » and several sentences in one string: each part on its own.
Anything not known stays as it is (names from mods, paths, room ids). tools: missing() lists what was left."""
from __future__ import annotations

import re
from functools import lru_cache

from .worldmap import TYPES, TYPES_EN

CYR = re.compile(r"[А-Яа-яІіЇїЄєҐґ]")

WORDS = {
    # undo steps (pzwe/history.py LABELS) and their messages
    "Перейменування": "Rename", "Підвал": "Basement", "Переміщення підвалу": "Basement moved",
    "Видалення підвалу": "Basement removed", "Перенесення будинку": "House moved",
    "Скасування перенесення": "Move taken back", "Знесення будинку": "House demolished",
    "Повернення будинку": "House restored", "Розчищення ділянки": "Area cleared",
    "Повернення рослин": "Plants restored", "Додано на карту": "Added to the map",
    "Прибрано з карти": "Removed from the map", "Облаштування бункера": "Bunker furnished",
    "Немає що скасовувати": "Nothing to undo", "Немає що повертати": "Nothing to redo",
    "Проєкт змінено поза редактором після цього кроку: скасувати його вже не можна":
        "The project was changed outside the editor after this step: it can no longer be undone",
    "Зона гри": "Game zone", "Зміна зони": "Zone changed", "Видалення зони": "Zone removed",
    "Паркінг": "Parking", "Тип зомбі": "Zombie type", "Місто": "Town", "Трейлерний парк": "Trailer park",
    "Ферма": "Farm", "Поля ферми": "Farmland", "Ліс": "Forest", "Глухий ліс": "Deep forest", "Зарості": "Vegetation",
    "Дорога": "Road",
    "Вершини багатокутника мають бути парами цілих чисел": "Polygon corners must be pairs of whole numbers",
    "Вершини багатокутника повторюються": "The polygon has the same corner twice",
    "Багатокутник не має площі": "The polygon has no area",
    "Сторона багатокутника повертає назад по собі": "A side of the polygon turns back along itself",
    "Сторони багатокутника перетинаються або торкаються": "Sides of the polygon cross or touch",
    "Паркінг можливий лише на рівні землі": "Parking is possible only on the ground level",
    "Виберіть, які зомбі тут будуть": "Choose which zombies will be here",
    "Зона має бути або прямокутником, або багатокутником": "A zone is either a rectangle or a polygon",
    "Зона порожня": "The zone is empty", "Зона виходить за карту": "The zone goes beyond the map",
    "Багатокутник не накриває жодної клітинки": "The polygon covers no square",
    "Рівень зони має бути від -32 до 31": "The zone level must be from -32 to 31",
    "Тут не вміщується жодне місце для машини: потрібно 3×5 клітинок (на північ чи південь) або 5×3 (на схід чи захід)":
        "No car fits here: 3×5 squares are needed (facing north or south) or 5×3 (east or west)",
    "Частина зони лежить поза картою гри.": "Part of the zone is outside the game's map.",
    "Природну зону вирівняно по квадратах 8×8: так її читає гра.":
        "The terrain zone is aligned to 8×8 squares: that is how the game reads it.",
    "Паркінг заходить на воду.": "The parking goes over water.",
    # towns
    "Малдро": "Muldraugh", "Вест-Пойнт": "West Point", "Ріверсайд": "Riverside", "Роузвуд": "Rosewood",
    "Марч-Рідж": "March Ridge", "Луїсвілл": "Louisville", "Екрон": "Ekron", "Ірвінгтон": "Irvington",
    "Бранденбург": "Brandenburg", "Еко-Крік": "Echo Creek", "Веллі-Стейшн": "Valley Station",
    "Фаллас-Лейк": "Fallas Lake",
    # supply sets (also lower case: the summary lists them that way) and cars
    "Їжа": "Food", "Вода": "Water", "Ліки": "Medicine", "Зброя": "Weapons", "Інструменти": "Tools",
    "Світло й вогонь": "Light and fire", "Рюкзаки": "Bags", "Генератор і бензин": "Generator and petrol",
    "Мала легковичка": "Small car", "Легковик": "Car", "Універсал": "Station wagon", "Сучасне авто": "Modern car",
    "Розкішне авто": "Luxury car", "Спорткар": "Sports car", "Позашляховик SUV": "SUV",
    "Позашляховик": "Off-road vehicle", "Пікап": "Pickup", "Фургон-пікап": "Pickup van", "Фургон": "Van",
    "Вантажний фургон": "Cargo van",
    # placement kinds and entry kinds
    "Урядовий бункер": "Government bunker", "Секретний бункер": "Secret bunker",
    "Бункер холодної війни": "Cold War bunker", "Бункер (Джеймітон)": "Bunker (Jamieton)", "Бункер": "Bunker",
    "Тунель санаторію": "Sanatorium tunnel", "Підвал в'язниці": "Prison basement", "Підвал поліції": "Police basement",
    "Підвал банку": "Bank basement", "Підвал школи": "School basement", "Підвал ресторану": "Restaurant basement",
    "Підвал крамниці": "Store basement", "Підвал торгового центру": "Mall basement",
    "Підвал збройової крамниці": "Gun store basement", "Підвал фермерського будинку": "Farmhouse basement",
    "Підвал багатоквартирного будинку": "Apartment building basement", "Підземна парковка": "Underground parking",
    "Котлован басейну": "Pool pit", "Підвал старих крамниць": "Old shops basement", "Підвал будинку": "House basement",
    "Вхід надворі": "Entrance outside", "Вхід усередині": "Entrance inside",
    "Вхід усередині будинку": "Entrance inside the house", "Над підземною частиною стоїть": "Standing over the underground part",
    "інше": "other", "сходи виходять за стіни": "the stairs go beyond the walls",
    "стіни, двері чи меблі": "walls, doors or furniture", "машини (3×5 клітинок)": "the car (3×5 squares)",
    "цієї клітинки": "this square",
    # whole messages without values
    "Створіть новий світ: у вже почату гру підвали й зміни карти не потраплять.":
        "Create a new world: basements and map changes do not get into a game already started.",
    "Сервер вікна не відповів за 10 с.": "The window's server did not answer within 10 s.",
    "Тут немає будинку": "There is no house here", "Тут вода.": "Water here.",
    "Вікно вже відкрите.": "The window is already open.",
    "Гравець почав гру в точці старту.": "The player started the game at the start point.",
    "У проєкті немає ні підвалів, ні змін карти": "The project has no basements and no map changes",
    "Над частиною підземелля вода (річка чи озеро).": "Part of the underground is under water (a river or a lake).",
    "Назва мода: лише латинські літери, цифри, _ і -": "Mod id: Latin letters, digits, _ and - only",
    "У проєкті немає жодного розміщення": "The project has no placements",
    "Тут немає будинку з приміщеннями на землі": "There is no house with ground-floor rooms here",
    "Сходи частково в будинку, частково надворі: їх перетинає стіна. Поставте їх повністю всередині або повністю надворі.":
        "The stairs are partly inside the house and partly outside: a wall crosses them. Put them fully inside or fully outside.",
    "не вдалося прочитати кімнати цього підвалу": "this basement's rooms could not be read",
    "виберіть хоч один набір для схованки": "choose at least one set for the stash",
    "напрям: N, E, S або W": "direction: N, E, S or W",
    "машину можна поставити лише на землю (рівень 0)": "a car can only stand on the ground (level 0)",
    "На карті гри (М) контур будинку лишиться: карту гри знос не змінює":
        "The game's map (M) keeps the house outline: demolition does not change the game's map",
    "Гра може згодом вирощувати траву й кущі на вільній землі (ерозія), як і всюди":
        "Over time the game may grow grass and bushes on free ground (erosion), as everywhere",
    "Нове місце разом із двором заходить у сусідню клітинку карти: посуньте на кілька клітинок":
        "The new place with its yard reaches into the next map cell: move it a few squares",
    "Будинок разом із двором стоїть на межі двох клітинок карти (cell): такий поки не зношу":
        "The house with its yard stands on the border of two map cells: such houses are not demolished yet",
    "У будинку є підвал: його теж не стане": "The house has a basement: it disappears too",
    "Порожня ділянка": "Empty plot", "Тут нема чого вирубувати": "Nothing to clear here",
    "Завелика будівля (понад 120 клітинок)": "The building is too big (over 120 squares)",
    "Будинок стоїть на межі двох клітинок карти (cell): такий поки не переношу":
        "The house stands on the border of two map cells: such houses are not moved yet",
    "На новому місці немає карти гри": "There is no game map at the new place",
    "Цей будинок уже знесено в проєкті": "This house is already demolished in the project",
    "Завантаження вже йде: дочекайтеся кінця": "A download is already running: wait for it to finish",
    "немає у Workshop": "not in the Workshop", "підписка в Steam": "Steam subscription",
    "уже скачано, оновлень немає": "already downloaded, no updates", "SteamCMD не скачав": "SteamCMD did not download it",
    "Конвертація вже йде: дочекайтеся кінця": "A conversion is already running: wait for it to finish",
    "У цьому моді немає карт B41 (лоти 10×10): конвертувати нічого":
        "This mod has no B41 maps (10×10 lots): nothing to convert",
    "Lua і скрипти мода скопійовано як є: під B42 їх, можливо, доведеться правити (перевірте мод у грі)":
        "The mod's Lua and scripts are copied as they are: they may need changes for B42 (check the mod in the game)",
    "Завантаження PZ Mapping Tools": "Downloading PZ Mapping Tools",
    "шукаю останній випуск на GitHub": "looking for the latest release on GitHub",
    "Розпакування PZ Mapping Tools": "Unpacking PZ Mapping Tools", "Збирання тайлів": "Building the tiles",
    "Налаштування PZTools.ini": "PZTools.ini settings", "Готово": "Done",
    "в архіві немає PZWorldEd.exe": "the archive has no PZWorldEd.exe", "ПОМИЛКА:": "ERROR:",
    "Архів завеликий (понад 4 ГБ у розпакованому вигляді)": "The archive is too big (over 4 GB unpacked)",
    "Потрібен .zip мода або тека мода": "A mod .zip or a mod folder is needed",
    "Немає такого комплекту: спершу editor_kits": "No such set: call editor_kits first",
    "Лише у вбудованому режимі.": "Embedded mode only.",
    "Запит завеликий (понад 1 МБ)": "The request is too big (over 1 MB)",
    "Тіло запиту має бути об'єктом JSON": "The request body must be a JSON object",
}
# building type labels in lower case (used in «стоїть будівель: житло, офіси»)
WORDS.update({TYPES[k][0].lower(): TYPES_EN[k].lower() for k in TYPES})
WORDS.update({k.lower(): v.lower() for k, v in list(WORDS.items()) if len(k.split()) <= 3 and k[:1].isupper()})

MESSAGES = {  # Ukrainian template («{}» in order) -> English template ({0}, {1}… may change order)
    "Мод {} уже є: відкрийте його": "The mod {0} already exists: open it",
    "Немає проєкту {}": "No project {0}",
    "невідомий тип зони: {}": "unknown zone type: {0}",
    "Назва зони: до {} символів, без керівних": "Zone name: up to {0} characters, no control characters",
    "Багатокутник має мати від 3 до {} вершин": "A polygon must have from 3 to {0} corners",
    "Зона завелика: до {} клітинок на сторону": "The zone is too big: up to {0} squares per side",
    "Назви «{}» у файлах гри немає: зона діятиме лише з модом, який її додає.":
        "The game's files have no name “{0}”: the zone will work only with a mod that adds it.",
    "Перетинається із зоною {} того самого виду.": "Overlaps zone {0} of the same kind.",
    "Тут уже є стоянка гри (зон: {}): машин може стати більше, ніж місць.":
        "The game already has parking here (zones: {0}): there may be more cars than places.",
    "Паркінг заходить на будівлю ({}).": "The parking goes over a building ({0}).",
    "На стоянці є дерева чи інші перешкоди (клітинок: {}): там машини можуть не з'явитися.":
        "There are trees or other obstacles on the parking (squares: {0}): cars may not appear there.",
    "У проєкті вже {} зон, більше не можна": "The project already has {0} zones, no more are allowed",
    "Немає зони {}": "There is no zone {0}",
    "Зони гри: {}.": "Game zones: {0}.",
    "{} «{}» на {},{}: місць для машин {}": "{0} “{1}” at {2},{3}: places for cars {4}",
    "{} «{}» на {},{}: {}×{}": "{0} “{1}” at {2},{3}: {4}×{5}",
    "Зону {} не перевірено: вона далеко від гравця.": "Zone {0} was not checked: it is far from the player.",
    "Зона {} ({}) є в грі.": "Zone {0} ({1}) is in the game.",
    "Зони {} ({}) у грі не видно.": "Zone {0} ({1}) is not in the game.",
    "Підвали модів {} і {} накладаються на {},{}: гра поставить лише один із них":
        "The basements of mods {0} and {1} overlap at {2},{3}: the game places only one of them",
    "Мод {} змінює карту там, де мод {} ставить підвал ({},{})":
        "Mod {0} changes the map where mod {1} places a basement ({2},{3})",
    "Моди {} і {} обидва замінюють клітинку карти {},{}: діятиме лише одна з них (порядок задає Map=)":
        "Mods {0} and {1} both replace map cell {2},{3}: only one of them takes effect (Map= sets the order)",
    "Підвал мода {} на {},{} стоїть у клітинці, яку замінює мод {}: гра його не поставить, якщо карта цього мода є в Map=":
        "The basement of mod {0} at {1},{2} is in a cell that mod {3} replaces: the game will not place it "
        "if that mod's map is in Map=",
    "Тіло запиту — не JSON: {}": "The request body is not JSON: {0}",
    "На місці {} стоїть: {}. Виберіть вільніше місце.": "At the place of {0} there is: {1}. Choose a freer place.",
    "Не знайдено теку гри {}: запустіть Project Zomboid хоч раз і повторіть.":
        "The game folder {0} was not found: start Project Zomboid at least once and try again.",
    "Для ліфта в бункері підпишіться в Steam Workshop на Bunker Lift ({}).":
        "For the lift in the bunker, subscribe to Bunker Lift in the Steam Workshop ({0}).",
    "Під час створення світу виберіть карту «{}» над «Muldraugh, KY» (перенесені й знесені будинки).":
        "When creating the world, put the map “{0}” above “Muldraugh, KY” (moved and demolished houses).",
    "У грі: «Моди» → увімкніть «{}» і «Bunker Lift».": "In the game: “Mods” → enable “{0}” and “Bunker Lift”.",
    "У грі: «Моди» → увімкніть «{}».": "In the game: “Mods” → enable “{0}”.",
    "Що ще є в моді: {}.": "What else the mod has: {0}.",
    "Сюди не можна: {}": "Not possible here: {0}",
    "{} на {},{}: {}": "{0} at {1},{2}: {3}",
    "Схованку на {},{} не перевірено. Це місце далеко від гравця: гра його ще не завантажила, тож ящик з'явиться, коли гравець підійде.":
        "The stash at {0},{1} was not checked. This place is far from the player: the game has not loaded it yet, so the crate appears when the player comes near.",
    "Машину на {},{} не перевірено. Це місце далеко від гравця: гра його ще не завантажила, тож воно з'явиться, коли гравець підійде.":
        "The car at {0},{1} was not checked. This place is far from the player: the game has not loaded it yet, so it appears when the player comes near.",
    "Машину на {},{} не перевірено.": "The car at {0},{1} was not checked.",
    "Машина на {},{}: {}.": "Car at {0},{1}: {2}.",
    "Гравець з'явився на {}, а не в точці старту.": "The player appeared at {0}, not at the start point.",
    "Схованки на {},{} не видно.": "The stash at {0},{1} is not seen.",
    "Схованка на {},{}: ящик, предметів у ньому {}.": "Stash at {0},{1}: a crate with {2} items.",
    "Машини на {},{} не видно.": "The car at {0},{1} is not seen.",
    "Над підземною частиною стоїть будівель: {} ({}). Під землею вона їм не заважає.":
        "Buildings standing over the underground part: {0} ({1}). Underground it does not get in their way.",
    "{}, {} (найближче місто — {})": "{0}, {1} (nearest town: {2})",
    "Вхід усередині будинку (кімната: {}). Гра проріже підлогу й поставить сходи вниз, як у ванільних підвалах.":
        "The entrance is inside the house (room: {0}). The game cuts the floor and puts stairs down, as in vanilla basements.",
    "У будинку на місці сходів ({},{}) стоїть: {}. Потрібна чиста підлога без стін, дверей і меблів.":
        "In the house, at the stairs ({0},{1}) there is: {2}. A clear floor without walls, doors and furniture is needed.",
    "Вода на вході ({},{}).": "Water at the entrance ({0},{1}).",
    "Перетинається з іншим розміщенням ({} на {},{}).": "Overlaps another placement ({0} at {1},{2}).",
    "Клітинка {},{} не належить карті: гра пропустить підвал.": "Cell {0},{1} is not part of the map: the game skips the basement.",
    "Під землею вже є приміщення: {}.": "There are rooms underground already: {0}.",
    "На вході ({},{}) стоїть: {}.": "At the entrance ({0},{1}) there is: {2}.",
    "Під землею є тайли (наприклад, на {},{}).": "There are tiles underground (for example at {0},{1}).",
    "Вхід на асфальті чи дорозі ({},{}). Гра проріже діру під сходи, тож перевірте, чи це не проїжджа частина.":
        "The entrance is on asphalt or a road ({0},{1}). The game cuts a hole for the stairs, so check that it is not a driveway.",
    "координати поза картою: {},{},{}": "coordinates outside the map: {0},{1},{2}",
    "{} на {},{} (ключ у бардачку, повний бак)": "{0} at {1},{2} (key in the glove box, full tank)",
    "Без зомбі в радіусі {} клітинок від {},{}": "No zombies within {0} squares of {1},{2}",
    "невідомий вид: {}": "unknown kind: {0}",
    "Старт нової одиночної гри на {},{} (рівень {}, з увімкненим ліхтариком)":
        "A new single-player game starts at {0},{1} (level {2}, with a lit torch)",
    "Старт нової одиночної гри на {},{}": "A new single-player game starts at {0},{1}",
    "невідома машина {}": "unknown car {0}",
    "радіус зони від {} до {} клітинок": "zone radius from {0} to {1} squares",
    "Схованка на {},{} (рівень {}): {}": "Stash at {0},{1} (level {2}): {3}",
    "Схованка на {},{}: {}": "Stash at {0},{1}: {2}",
    "На {},{} немає будівлі": "No building at {0},{1}",
    "На {},{} немає будинку гри": "No game house at {0},{1}",
    "Поруч інша будівля ({}): її та клітинку навколо неї не чіпаю, тож між ними може лишитись шматок двору":
        "Another building is next to it ({0}): it and the square around it are not touched, so a piece of yard may stay between them",
    "У проєкті немає знесеного будинку №{}": "The project has no demolished house no. {0}",
    "Завелика ділянка: найбільше {}×{} клітинок": "The plot is too big: at most {0}×{1} squares",
    "Ділянка зачіпає {} клітинки карти: мод замінить кожну своєю копією (більший мод)":
        "The plot touches {0} map cells: the mod replaces each with its own copy (a bigger mod)",
    "У ділянці є будівлі ({} клітинок з кімнатами): їх не чіпаю":
        "The plot has buildings ({0} squares with rooms): they are not touched",
    "У проєкті немає вирубаної ділянки №{}": "The project has no cleared plot no. {0}",
    "У проєкті немає перенесеного будинку №{}": "The project has no moved house no. {0}",
    "Це перенесений будинок №{}: приберіть перенесення, а не зносьте":
        "This is moved house no. {0}: remove the move instead of demolishing it",
    "Тут стоять сходи підвалу проєкту ({}): вони опиняться на порожній ділянці":
        "The stairs of a project basement are here ({0}): they would end up on an empty plot",
    "На новому місці вода: {} клітинок": "Water at the new place: {0} squares",
    "Двір накриє дорогу: {} клітинок": "The yard covers a road: {0} squares",
    "Тут є паркан чи стіна: {} клітинок; у дворі їх не стане, а поруч лишаться обрізані кінці":
        "There is a fence or wall here: {0} squares; it disappears in the yard, and cut ends stay next to it",
    "Клітинки карти {},{} немає в грі": "Map cell {0},{1} is not in the game",
    "Будинок зроблено з тайлів самого мода, яких у грі немає: {}. Такі будинки поки не переношу":
        "The house is made of the mod's own tiles that the game does not have: {0}. Such houses are not moved yet",
    "На новому місці вже є будівля (кімнати: {})": "There is already a building at the new place (rooms: {0})",
    "Предмета {} у Workshop немає": "Item {0} is not in the Workshop",
    "Немає SteamCMD: {}": "No SteamCMD: {0}",
    "Старий мод вимагав: {}. Ці моди теж мають бути під B42": "The old mod required: {0}. These mods must be for B42 too",
    "Мод {} уже є (overwrite=True, щоб замінити)": "The mod {0} already exists (overwrite=True to replace it)",
    "Карта «{}» є в моді двічі: узято перший варіант": "The map “{0}” is in the mod twice: the first one is used",
    "Для {} у mod.info немає номера tiledef: допишіть його вручну": "mod.info has no tiledef number for {0}: add it by hand",
    "з пакетів гри в {} (1–3 хв)": "from the game's packs into {0} (1–3 min)",
    "у випуску {} немає zip для Windows": "release {0} has no zip for Windows",
    "Project Zomboid не знайдено ({}). Задайте змінну PZWE_GAME_DIR.": "Project Zomboid was not found ({0}). Set PZWE_GAME_DIR.",
    "{}: {} з {} МБ": "{0}: {1} of {2} MB",
    "{} з {} аркушів": "{0} of {1} sheets",
    "У моді «{}» немає будівлі {}": "The mod “{0}” has no building {1}",
    "Мод «{}» ще не відкрито": "The mod “{0}” has not been opened yet",
    "{}: невідомий формат лотів": "{0}: unknown lot format",
    "Гараж на {} маш.; поверхів: {}": "Garage for {0} cars; floors: {1}",
    "Сходи вниз — у кімнаті «{}» ({}, {}); можливих місць для сходів: {}":
        "Stairs down in the room “{0}” ({1}, {2}); possible stairs spots: {3}",
    "Будинок стоїть окремо: найближча інша будівля за {} клітинок":
        "The house stands alone: the nearest other building is {0} squares away",
}


LISTS = {"Що ще є в моді: {}."}  # templates whose value is a «; » list; other values never hold «;»


def _compile(uk: str) -> re.Pattern:
    """A value next to «,» or «×» without a space is a number (coordinates, sizes): «на {},{}», «{}×{}»."""
    parts = uk.split("{}")
    rx = re.escape(parts[0])
    any_value = "(.+?)" if uk in LISTS or ";" in uk else "([^;]+?)"
    for i, nxt in enumerate(parts[1:]):
        before, after = parts[i][-1:], nxt[:1]
        num = before in (",", "×") or after in (",", "×")
        rx += (r"(-?\d+)" if num else any_value) + re.escape(nxt)
    return re.compile("^" + rx + "$", re.S)


# the longest fixed text first, so «… і «Bunker Lift».» wins over «…».
_TEMPLATES = sorted(((_compile(k), v, len(k.replace("{}", ""))) for k, v in MESSAGES.items()), key=lambda t: -t[2])
_SENT = re.compile(r"(?<=[.!?])\s+(?=[А-ЯІЇЄҐA-Z])")
_SEEN: set[str] = set()


@lru_cache(maxsize=20000)
def tr(s: str, depth: int = 0) -> str:
    if not CYR.search(s) or depth > 8:
        return s
    if s in WORDS:
        return WORDS[s]
    for rx, en, _ in _TEMPLATES:
        m = rx.match(s)
        if m:
            return en.format(*(tr(g, depth + 1) for g in m.groups()))
    parts = _SENT.split(s)
    if len(parts) > 1:
        out = [tr(p, depth + 1) for p in parts]
        if out != parts:
            return " ".join(out)
    for sep in ("; ", ", "):
        if sep in s:
            parts = s.split(sep)
            out = [tr(p, depth + 1) for p in parts]
            if out != parts:
                return sep.join(out)
    _SEEN.add(s)
    return s


# values under these keys are ids, names or paths: never translated
SKIP_KEYS = {"group", "groups", "name", "mod_id", "id", "uk", "mod", "dir", "file", "path", "screenshot", "work",
             "src", "root", "basement", "script", "room", "rooms", "rooms_uk", "room_uk", "title", "kind", "info",
             "kit_title", "town"}


def translate(obj, key: str | None = None):
    """A copy of a JSON-like answer with its messages in English."""
    if isinstance(obj, str):
        return obj if key in SKIP_KEYS else tr(obj)
    if isinstance(obj, list):
        return obj if key in SKIP_KEYS else [translate(v, key) for v in obj]
    if isinstance(obj, dict):
        return {k: (v if k.endswith("_en") else translate(v, k)) for k, v in obj.items()}
    return obj


def missing() -> list[str]:
    """Ukrainian strings met since the start that had no English (for adding them here)."""
    return sorted(_SEEN)
