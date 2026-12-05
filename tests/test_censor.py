import pytest

from userbot.censor import REPLACEMENTS, clean
from userbot.safety import looks_like_command


@pytest.mark.parametrize("text, expected", [
    ("да блять, опять", "да блин, опять"),
    ("БЛЯЯЯТЬ!!!", "БЛИН!!!"),
    ("Сука, ну как так", "Зараза, ну как так"),
    ("(сука)", "(зараза)"),
    ("иди нахуй", "иди нафиг"),
    ("мне похуй", "мне пофиг"),
    ("это пиздец", "это капец"),
    ("какая-то хуйня", "какая-то ерунда"),
    ("ты заебал", "ты достали"),
    ("полный п***ц", "полный капец"),
    ("х*й знает", "фиг знает"),
    ("xyй знает", "фиг знает"),
    ("cyka", "зараза"),
    ("х у й тебе", "фиг тебе"),
    ("он мудак\nи долбоёб", "он чудак\nи балбес"),
    ("распиздяй", "капец"),
    ("*блять*", "*блин*"),
    ("#сука", "#зараза"),
    ("е6ать", "офигеть"),
    ("кого трахнуть", "кого любить"),
    ("оттрахал", "любить"),
])
def test_obscene_words_are_replaced(text, expected):
    assert clean(text) == expected


@pytest.mark.parametrize("text", [
    "страх", "без страха", "подстрахую", "застраховать", "трахея", "трахеит",
    None, "", "   ", "Привет, как дела?", "себя", "себе", "о себе", "тебе", "хлеб", "небо", "учёба", "погреб",
    "гребля", "три рубля", "у корабля", "употреблять", "оскорблять", "команда", "страховка", "я страхую",
    "стало хуже", "не психуй", "мебель", "я требую", "колеблется", "мудрый", "сук на дереве", "сучья и сучок",
    "мандарин", "я у мамы", "a b c d", "https://vk.com/id1", "5 * 3 = 15",
    "купил на ebay", "всухую", "насухую", "сухую траву", "к небу", "поезд и подъезд", "***", "my_var", "@durov",
    "o_O", "O_O", "О_о", "0_0", "https://vk.com/o_O", "3*a", "c*a", "x*o", "с*е", "п*а", "о*о", "п**ц",
])
def test_ordinary_text_is_left_alone(text):
    assert clean(text) is None


def test_cleaned_text_is_never_cleaned_again():
    assert [w for w in REPLACEMENTS if clean(w) is not None] == []
    assert clean(clean("блять сука нахуй пиздец")) is None


def test_replacements_are_not_vk_bot_commands():
    assert [w for w in REPLACEMENTS if looks_like_command(w)] == []
