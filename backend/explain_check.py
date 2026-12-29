"""Проверка ответа LLM. Аналитик видит только текст, в котором каждое число, счёт и шаг есть в фактах."""
import re
import unicodedata

CIRCLES = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
MIN_SENTENCES, MAX_SENTENCES, MAX_CHARS = 2, 8, 1200
MONEY_TOLERANCE = 0.02  # округлённая сумма не дальше этого от настоящей: иначе 2 772 265 прошло бы как «3 млн»
MONEY_FROM = 1000  # такое число без единицы измерения считаем суммой: «от 824 000 до 977 000 ₸»

# Корни, а не слова целиком: так ловятся все падежи
FORBIDDEN = re.compile(r"мошен|соучаст|преступ|винов|\bвин(?:а|ы|е|у|ой)\b|блокир|отмыв|отмыт|украл|украд|краж|незаконн|обнал|террор|полици"
                       r"|замор[оа]|аферист|жулик|криминал|винен|обман|нарушител|\bвор(?:а|ы|у|ом|ов)?\b|\bчист(?:ый|ая|ое|ого|ым|ой|о|а)?\b|\bне (?:нужн|треб)"
                       r"|алая[қғ]|қылмыс|кінә|сыбайлас|бұғатта|ұрла|ұрлы|жылыстат|тоқтат|\bтаза\b|қажеті жоқ")

UNIT = (r"(?:\s*(?P<percent>%|процент|пайыз)|\s*(?P<hours>ч\b|час|сағ)|\s*(?P<days>дн[еяйи]|день|күн)"
        r"|\s*(?P<count>человек|люд|отправит|получат|счет|перевод|адам|жіберуш|алушы|шот|аударым)|(?:\s*(?P<scale>млрд|миллиард|млн|миллион|тыс|мың)[а-яәғқңөұүһі]*\.?)?"
        r"\s*(?P<currency>₸|тенге|теңге|тг\b|kzt)?)")  # текст сюда приходит строчными
NUMBER = re.compile(r"(?P<value>\d+(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?(?!\d)|\d{1,3}(?:,\d{3}){2,}(?!\d)|\d+(?:[.,]\d+)?)" + UNIT)
SCALES = {"тыс": 1e3, "мың": 1e3, "млн": 1e6, "миллион": 1e6, "млрд": 1e9, "миллиард": 1e9}

# Числа словами. «Один» и «бір» не проверяем: чаще это не число, а «некий»
RU_WORDS = {r"дв(?:а|е|ух|ум|умя|ое|оих)": 2, r"тр(?:и|ех|ем|емя|ое|оих)": 3, r"четыр\w*|четвер\w*": 4, r"пят(?:ь|и|ью|еро)": 5,
            r"шест(?:ь|и|ью|еро)": 6, r"сем(?:ь|и|ью|еро)": 7, r"вос[еь]м(?:ь|и|ью|еро)": 8, r"девят(?:ь|и|ью|еро)": 9,
            r"десят(?:ь|и|ью|еро|к\w*)": 10, r"одиннадцат\w*": 11, r"двенадцат\w*": 12, r"тринадцат\w*": 13, r"четырнадцат\w*": 14,
            r"пятнадцат\w*": 15, r"шестнадцат\w*": 16, r"семнадцат\w*": 17, r"восемнадцат\w*": 18, r"девятнадцат\w*": 19,
            r"двадцат\w*": 20, r"тридцат\w*": 30, r"сорока?": 40, r"пят(?:ь|и)десят\w*": 50, r"шест(?:ь|и)десят\w*": 60,
            r"сем(?:ь|и)десят\w*": 70, r"вос[еь]м(?:ь|и)десят\w*": 80, r"девяност\w*": 90, r"сто|ста|сотн\w*": 100}
KZ_ENDING = r"(?:еу|[ыі]?нш[ыі]|[тд][ае]н|[кқгғ][ае])?"
KZ_WORDS = {rf"{stem}{KZ_ENDING}": value for stem, value in {
    "екі": 2, "үш": 3, "төрт": 4, "бес": 5, "алты": 6, "жеті": 7, "сегіз": 8, "тоғыз": 9, "жиырма": 20, "отыз": 30, "қырық": 40,
    "елу": 50, "алпыс": 60, "жетпіс": 70, "сексен": 80, "тоқсан": 90}.items()} | {"екеу": 2, "он": 10, "жүз": 100}
WORDS = {lang: re.compile("|".join(rf"(?P<n{n}>\b(?:{form})\b)" for n, form in enumerate(words)))
         for lang, words in (("ru", RU_WORDS), ("kz", KZ_WORDS))}
VALUES = {"ru": list(RU_WORDS.values()), "kz": list(KZ_WORDS.values())}
SHARES = re.compile(r"\b(?:половин\w*|вполовину|вдвое|втрое|вчетверо|треть\w*|четверть\w*|жарты\w*)")

# Где кольцо началось и закончилось. По-русски счёт стоит после глагола, по-казахски перед ним
RU_ENDS = re.compile(r"заверш|законч|верну|возвра|начал(?:ся|ось|ась|ись)|начина")
KZ_ENDS = re.compile(r"бастал|аяқтал|оралд|қайтып")
RING = re.compile(r"кольц|\bкруг(?:а|у|ом|е)?\b|тұйық")
GATHER = re.compile(r"сбор|собра|собир|разда|веер|жина|тарат|желпуіш")
LIKE = re.compile(r"похож|напомина|ұқса")  # фраза с выводом, на какую схему это похоже
NEAR = 60  # знаков от глагола до счёта

KZ_LETTERS = set("әғқңөұүһі")
RU_IN_KZ = re.compile(r"\b(?:это|и|на|в|с|что|или|для|по|из|похоже|деньги|счет\w*|подозрительн\w*)\b")  # «не» есть и в казахском
STEP_LISTS = re.compile(r"шаг\w*\s+(?:№\s*|с\s+)?(\d{1,2}(?:\s*(?:,|и|по|–|-)\s*\d{1,2})*)(?![\d ]*\d)"
                        r"|(?<![\d,.])(\d{1,2})(?:\s*-\s*[а-яі]{1,3})?\s*-?\s*(?:шаг|қадам)")
STEP_MARK = re.compile(r"(?<![\d,.])(\d{1,2})\)")  # «4)» и «(4)»
ORDINALS = ("перв|бірінш", "втор|екінш", "трет|үшінш", "четверт|төртінш", "пят|бесінш", "шест|алтынш", "седьм|жетінш",
            "восьм|сегізінш", "девят|тоғызынш", "десят|онынш")
ORDINAL_STEPS = re.compile("|".join(rf"(?P<n{n}>\b(?:{form})\w*\s+(?=шаг|қадам))" for n, form in enumerate(ORDINALS, 1)))

# «29 ч 32 мин», «29 сағат 32 минутта», «4 мин». Дробных часов на экране нет нигде, поэтому и от LLM их не берём
DURATION = re.compile(r"(?<![\d.,])(?:(?P<hours>\d+)\s*(?:ч\b\.?|час\w*|сағ\w*)\s*(?:(?:и|пен|мен)\s+)?)?(?P<minutes>\d{1,3})\s*мин(?:ут\w*|\b\.?)")
HOUR_FRACTION = re.compile(r"\d[.,]\d+\s*(?:ч\b|час|сағ)")

# Чего в фактах не бывает: числа там в часах, минутах, днях, штуках, процентах и тенге
OTHER_UNITS = re.compile(r"доллар|рубл|\bевро\b|\b(?:usd|eur|rub)\b|[$€₽£]|\d\s*-?\s*(?:сек(?:унд|\b)|недел|месяц|мес\b|лет\b|год|сут(?:ок|к)"
                         r"|апта|ай(?:да|дан|ға)?\b|жыл(?!дам)|тәулік)")
MONTHS = ("январ|қаңтар", "феврал|ақпан", "март|наурыз", "апрел|сәуір", "ма[йя]|мамыр", "июн|маусым", "июл|шілде", "август|тамыз",
          "сентябр|қыркүйек", "октябр|қазан", "ноябр|қараша", "декабр|желтоқсан")
WORD_DATES = re.compile(r"(?:(?P<before>\d{4})\s+жыл\w*\s+)?\b(?P<day>\d{1,2})\s+(?:" + "|".join(rf"(?P<m{n}>(?:{form})\w*)" for n, form in enumerate(MONTHS, 1))
                        + r")(?:\s+(?P<after>\d{4})(?:\s*(?:год\w*|г\b\.?|жыл\w*))?)?")

# Буквы двух алфавитов в одном слове или буквы через пробел: так прячут запрещённое слово
HIDDEN_WORD = re.compile(r"[a-z][а-яәғқңөұүһі]|[а-яәғқңөұүһі][a-z]|(?<!\w)(?:[^\W\d_][\s.-]+){4,}[^\W\d_](?!\w)")


def expand(match):
    first, last = (CIRCLES.index(circle) for circle in match.groups())
    return CIRCLES[first:last + 1] or match.group()


def clean(text):
    """Без разметки и переносов: на экране это один абзац. «①–⑤» разворачиваем, чтобы у каждого шага была своя плашка."""
    # Обычные пробелы вместо особых: иначе строка рвётся посреди номера счёта. Знак «≈» не нужен: числа точные
    text = re.sub(r"≈\s*", "", re.sub(r"[\u00a0\u2007\u2009\u202f]", " ", text))
    text = "".join(char for char in text if char == "\n" or unicodedata.category(char) not in ("Cf", "Cc"))
    text = re.sub(r"^[ \t]*(?:[-•*]|#+|\d{1,2}[.)])[ \t]+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*\n\s*", " ", re.sub(r"[*`#]", "", text))
    text = re.sub(r"(?<![\w.])(\d+)\.(\d{1,2})(?![\w.]*\d)", r"\1,\2", text)  # «29.5» -> «29,5», даты не трогаем
    text = re.sub(r"(?<=\d)\s+%", "%", text)
    # «3000000 ₸» трудно прочитать. Без знака ₸ не трогаем: это может быть номер счёта
    text = re.sub(r"(?<![\w.,])\d{4,}(?=\s*₸)", lambda match: f"{int(match.group()):,}".replace(",", "\u00a0"), text)
    return re.sub(rf"([{CIRCLES}])\s*[–—-]\s*([{CIRCLES}])", expand, text).strip()


def steps_in(text):
    return sorted({CIRCLES.index(char) + 1 for char in text if char in CIRCLES})


def known(facts):
    """Числа, даты и счета из фактов. Баллы, оценка и номера шагов сюда не входят: их нельзя принять за часы или счета."""
    numbers, dates = {kind: [] for kind in ("percent", "money", "hours", "days", "count", "other")}, set()
    accounts = {facts["account"], *facts.get("roles", {})}

    def walk(name, value):
        if isinstance(value, dict):
            for key, inner in value.items():
                walk(key, inner)
        elif isinstance(value, list):
            for inner in value:
                walk(name, inner)
        elif name in ("from", "to", "source", "received_from", "sent_to", "start"):
            accounts.add(value)
        elif name.endswith("_date"):
            dates.add(value)
        elif isinstance(value, (int, float)) and name not in ("points", "score", "step", "received_step", "sent_step"):
            kind = next((kind for kind in ("percent", "kzt", "hours", "days") if kind in name.split("_")), "count")
            if name not in ("ratio", "source_score", "min_score"):
                numbers["money" if kind == "kzt" else kind].append(value)
            if kind not in ("percent", "kzt"):  # «отправителей: 25»: слова после числа нет, подойдёт любой вид
                numbers["other"].append(value)

    walk("", {key: facts.get(key, []) for key in ("reasons", "position", "steps", "links")})
    walk("steps", len(facts["steps"]))
    return numbers, dates, accounts


def rounded_from(value, unit, kind, facts):
    """Есть ли факт, который при таком округлении даёт это число."""
    return any(abs(value - fact) <= unit / 2 + 1e-9 * max(1, fact) and (kind != "money" or abs(value - fact) <= MONEY_TOLERANCE * fact)
               for fact in facts)


def unknown_number(text, facts):
    """Первое число, которого нет в фактах, как оно написано. Проценты ищем среди процентов, часы среди часов."""
    after = None  # «2,8–3 млн ₸»: единица стоит у второго числа, поэтому идём с конца
    wrong = None
    for match in reversed(list(NUMBER.finditer(text))):
        shown, unit_of = match["value"], match
        if not any(match.groups()[1:]) and after and re.fullmatch(r"\s*(?:–|—|-|до)\s*", text[match.end("value"):after.start()]):
            unit_of = after
        scale = unit_of["scale"]
        plain = re.sub(r"[ \u00a0\u202f]", "", shown)
        plain = plain.replace(",", "") if plain.count(",") > 1 else plain.replace(",", ".")
        factor = SCALES.get(scale, 1)
        value, unit = float(plain) * factor, factor * 10.0 ** -len(plain.partition(".")[2])
        kind = next((name for name in ("percent", "hours", "days", "count") if unit_of[name]), None)
        kind = kind or ("money" if scale or unit_of["currency"] or value >= MONEY_FROM else "other")
        if kind == "money" and "." not in plain:  # 2 770 000: нули в конце тоже округление
            unit *= 10 ** (len(plain) - len(plain.rstrip("0")))
        if not rounded_from(value, unit, kind, facts[kind]):
            wrong = shown
        after = match
    return wrong


def sentences(text):
    """Конец предложения: точка, а дальше заглавная буква, цифра или конец. Поэтому «млн. ₸» предложение не делит."""
    return [part for part in re.split(r"(?<=[.!?…])\s+(?=[«\"(]?[A-ZА-ЯЁӘҒҚҢӨҰҮҺІ\d@])", text) if part.strip()]


def wrong_ring_end(text, start, names, lang):
    """Назван ли началом или концом кольца не тот счёт: кольцо кончается там, где началось."""
    for part in sentences(text):
        for verb in (RU_ENDS if lang == "ru" else KZ_ENDS).finditer(part.casefold()):
            near = part[verb.end():verb.end() + NEAR] if lang == "ru" else part[max(0, verb.start() - NEAR):verb.start()]
            if (found := re.findall(names, near)) and found[0 if lang == "ru" else -1] != start:
                return True
    return False


def wrong_gathering(text, lang):
    """Сбор-раздача названа другой схемой. Название по-русски стоит после «похоже», по-казахски перед «ұқсайды».

    Всё предложение не годится: «собрали и раздали, что похоже на транзит».
    """
    for part in map(str.casefold, sentences(text)):
        for like in LIKE.finditer(part):
            named = part[like.end():] if lang == "ru" else part[:like.start()].rpartition(",")[2]
            if not GATHER.search(named):
                return True
    return False


def right_language(text, lang):
    letters = [char for char in text.casefold() if char.isalpha()]
    if sum("а" <= char <= "я" or char == "ё" or char in KZ_LETTERS for char in letters) < 0.8 * len(letters):
        return False
    if lang == "ru":
        return not KZ_LETTERS.intersection(letters)
    # Каждое предложение отдельно: иначе прошёл бы казахский текст с русским хвостом
    return all(KZ_LETTERS.intersection(part.casefold()) for part in sentences(text)) and not RU_IN_KZ.search(text.casefold())


def marked_steps(text):
    """Номера вида «4)» и «(4)». В «(отправителей: 25)» скобка закрывает фразу, это не номер."""
    for match in STEP_MARK.finditer(text):
        before = text[:match.start()]
        if before.endswith("(") or before.rfind("(") <= before.rfind(")"):
            yield int(match[1])


def wrong_word_date(match, dates):
    """«22 ноября 2026»: день и месяц должны быть в фактах, год тоже, если он назван."""
    month = next(int(name[1:]) for name, found in match.groupdict().items() if found and name[0] == "m")
    start, year = f"{int(match['day']):02}.{month:02}.", match["before"] or match["after"] or ""
    return not any(date.startswith(start) and date.endswith(year) for date in dates)


def problem(text, facts, lang):
    """Почему ответ нельзя показать, или None. Причина идёт в лог, поэтому самого текста в ней нет."""
    low = text.casefold().replace("ё", "е")
    if found := FORBIDDEN.search(low):
        return f"forbidden word {found.group()}"

    numbers, dates, accounts = known(facts)
    # Номера заменяем на @, чтобы их цифры не считались числами. К номеру может прирасти казахское окончание: «ACC16545-ке»
    names = "|".join(map(re.escape, sorted(accounts, key=len, reverse=True)))
    rest = re.sub(rf"(?<![\w-])(?:{names})(?![A-Za-z0-9_]|-[A-Za-z0-9])", "@", text)
    if re.search(r"[A-Za-z]+-?\d", rest):
        return "unknown account"
    if HIDDEN_WORD.search(rest.casefold()):
        return "mixed letters"
    if re.search(r"[A-Za-z]{4,}|[A-Za-z]_|_[A-Za-z]", rest):  # имя поля из данных или чужой язык
        return "foreign word"

    steps = {step["step"] for step in facts["steps"]}
    counted = ORDINAL_STEPS.sub(lambda match: f"{match.lastgroup[1:]} ", rest.casefold().replace("ё", "е"))
    listed = [int(number) for match in STEP_LISTS.finditer(counted) for number in re.findall(r"\d+", match.group())]
    for step in (*steps_in(rest), *listed, *marked_steps(counted)):
        if step not in steps:
            return f"unknown step {step}"
    plain = STEP_LISTS.sub(" ", re.sub(f"[{CIRCLES}]", " ", counted))
    plain = re.sub(r"между двумя(?= счет)", "между", plain)  # отправитель и получатель, а не число счетов в схеме

    for date in re.findall(r"\d{1,2}\.\d{1,2}\.\d{4}", plain):
        if date not in dates:
            return f"unknown number {date}"
        plain = plain.replace(date, " ")
    if wrong := next((match for match in WORD_DATES.finditer(plain) if wrong_word_date(match, dates)), None):
        return f"unknown number {wrong['day']}"
    plain = WORD_DATES.sub(" ", plain)
    if found := SHARES.search(plain) or next((char for char in plain if unicodedata.category(char) in ("No", "Nl")), None):
        return f"unknown number {found if isinstance(found, str) else found.group()}"
    plain = WORDS[lang].sub(lambda match: str(VALUES[lang][int(match.lastgroup[1:])]), plain)
    if HOUR_FRACTION.search(plain):
        return "fraction of an hour"
    times = {max(1, int(hours * 60 + 0.5)) for hours in numbers["hours"]}
    for match in DURATION.finditer(plain):
        if int(match["hours"] or 0) * 60 + int(match["minutes"]) not in times:
            return f"unknown number {match['hours'] or match['minutes']}"
    plain = DURATION.sub(" ", plain)
    if (wrong := unknown_number(plain, numbers)) is not None:
        return f"unknown number {wrong}"
    if found := OTHER_UNITS.search(plain):
        return f"unknown unit {found.group()}"

    if not MIN_SENTENCES <= len(sentences(rest)) <= MAX_SENTENCES or len(text) > MAX_CHARS:
        return "length"
    if not right_language(rest, lang):
        return "language"
    if "position" not in facts and RING.search(low):
        return "wrong scheme"
    if "position" not in facts and facts["steps"] and wrong_gathering(text, lang):
        return "wrong scheme"  # транзит у дропа тоже есть, но это только часть сбора-раздачи
    if "position" in facts and any(LIKE.search(part) and not RING.search(part) for part in map(str.casefold, sentences(text))):
        return "wrong scheme"  # у счёта в кольце есть и транзит, но главная схема кольцо
    if "position" in facts and wrong_ring_end(text, facts["position"]["start"], names, lang):
        return "wrong ring end"
    if facts["account"] not in text:
        return "account not mentioned"
    return None
