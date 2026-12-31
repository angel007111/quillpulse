"""Speech model catalog and local installation for TinyASR."""

from dataclasses import dataclass
from hashlib import sha256
import os
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from localization import interface_language, tr

MODEL_DIRECTORY = Path(os.environ["LOCALAPPDATA"]) / "VoiceInput" / "models"
MODEL_SOURCE = ("https://huggingface.co/TelegramMessenger/TinyASR/resolve/"
                "0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models/")


@dataclass(frozen=True)
class ModelPack:
    filename: str
    size: int
    checksum: str
    languages: str

    @property
    def path(self):
        return MODEL_DIRECTORY / self.checksum[:12] / self.filename


# Size and SHA-256 come from the pinned official model repository. Language codes
# follow the TinyASR demo, including its writing-system and dialect identifiers.
PACKS = (
    ModelPack("en-ru-uk.tzf.gz", 33400935,
              "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53", "en ru uk"),
    ModelPack("en-es-it-pt.tzf.gz", 32201841,
              "7f2dcfcf16abd076769291aff538afa48ae08697c1ec69b90c7b9896f28b2e20", "es it pt"),
    ModelPack("uz.tzf.gz", 34192838,
              "28593eb4d94907077162a508c3953913e25ee1ae7e1c49888812e86e4a955546", "uz-Latn uz-Latin-Russian uz-Cyrl"),
    ModelPack("fa.tzf.gz", 35815690,
              "88dce8f9af55e337f325834222808017fe5764a35e5a8ac52375b4779808e71f", "fa"),
    ModelPack("en-km.tzf.gz", 30127841,
              "3c967ecf85208ef859f8610084df306b844f01a82f072aeda1413f960774d590", "km"),
    ModelPack("ar.tzf.gz", 31288180,
              "ab77dcb6a17fd2b4b0d0ecf1534f6b1147ab28dbabcd6e5a4c4340bdd5eeb4e3", "ar ar-EG ar-Levantine ar-Gulf ar-IQ ar-MA ar-DZ ar-TN ar-LY ar-SD ar-YE ar-MR"),
    ModelPack("id-ms.tzf.gz", 31307736,
              "5f4dc3a9a59b4ffbac3dfcef3cbd487c1859cb3967f38c1400e7a85230ae7eac", "id ms"),
    ModelPack("fr-de.tzf.gz", 32274593,
              "bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226", "fr de"),
    ModelPack("zh.tzf.gz", 37248428,
              "533cd1ccf30fc6f4e0308dfa81f80f0323bacc51a927c1850a24e7a8e176bb59", "zh-Hans zh-Hant"),
    ModelPack("tr-az.tzf.gz", 31313496,
              "8c24de3262e4615cb0734a32be7ebf9e48eaddf60d9a9bfd4f95d16bb0691a78", "tr az"),
    ModelPack("hi-mr-ur.tzf.gz", 31845582,
              "e3e961db0dfb0fc7508b70015280a1e7aae97d5a458840ca08b7d475e59a94ed", "hi hi-Deva mr mr-Deva ur"),
    ModelPack("pl-cs-sk.tzf.gz", 31813763,
              "66ecf9a7b787e9dc77e8b1eb56357e38f309101ea8c531825b34961f8da891fd", "pl cs sk"),
    ModelPack("bg-sr-hr-bs-sl-mk.tzf.gz", 36792910,
              "5a0818f88129b4ca15a6e5684901329a056661d9b8b8025d69ac8bb242d9d189", "bg sr sr_latn hr bs sl mk"),
    ModelPack("ko.tzf.gz", 37771646,
              "90628502ceb88b0d06f7d47a0d01f2a2c5be7ff5df940050c8a58837396a24f0", "ko"),
    ModelPack("vi.tzf.gz", 36794068,
              "57435cb0ccc03aabd571b15fe550dcb5474f7abc75d4e7f541aaa7d5cf6d25fe", "vi"),
    ModelPack("nl-sv-no-da-is-af.tzf.gz", 38278216,
              "f3953e13b986071c11fc333ae6d9ca973fc0a67e9364fb5203e4ac7082e8d234", "nl sv no-Bokmål no-Nynorsk da is af"),
    ModelPack("ja.tzf.gz", 38764152,
              "a45ae9ceefd835f445129186d305162ee40a2c7603b2c8bd762e4a51cbb303d7", "ja ja-Hira ja-Kana"),
    ModelPack("he.tzf.gz", 37799563,
              "dcda824d137c690816796803af6dfccaab82beb3a1d9387e446803b12aa2d365", "he"),
    ModelPack("kk-ky.tzf.gz", 37766858,
              "9af0bc3bb49824d7c5e02a9f81118b19d5d8984af75479a8ab18e8e0ccc7bd12", "kk ky"),
    ModelPack("th-lo.tzf.gz", 36804870,
              "0293cfe94a3a344c308365e348570427d6436f7bcc737da961d69eedc4c2b7d8", "th lo"),
    ModelPack("my.tzf.gz", 35838550,
              "d0deec7b8c745e5f66424c3b98e745d300b0c5f881372a040216dfcbdffda7ce", "my"),
    ModelPack("gu-bn-pa-si-or-as.tzf.gz", 38290793,
              "5199fb8981ed019731d7baa1b078043607814b9c10ee76f0ef741a4583d9c83d", "gu pa si or as"),
    ModelPack("ta-te-kn-ml.tzf.gz", 38749394,
              "650a602c38c3472f0edc7aed79419fa059dc1b8887dc2e49e2333503add04853", "ta te kn ml"),
    ModelPack("hu-fi-et.tzf.gz", 37774766,
              "1a9748a89206e1dd0d34111d36e9c26e6ce81118da9258287601adcaaebca353", "hu fi et"),
    ModelPack("ro-sq.tzf.gz", 36809390,
              "3ded1e7a2330cf38ebabbf1521d90f91ab6f3c32fbf01be009910fc190546d91", "ro sq"),
    ModelPack("el.tzf.gz", 35845004,
              "d3f8672c1908d2bcc34c92ee33b32ea89deea0c0e94559b923d5b4a7f3cc2361", "el"),
    ModelPack("ka-hy.tzf.gz", 36813389,
              "28977ea8f4dae34968e1bc8f717dc8c34773fdbad97e5991c4fa369e22e5d73b", "ka hy"),
    ModelPack("yue.tzf.gz", 39728127,
              "8e7cce5aed5c546930259bb7f0eb5073b72194c2a403775b5b30e00c32fec29e", "yue"),
    ModelPack("lt-lv.tzf.gz", 36807639,
              "908d833e27a77289c20ff114b9567e45836d33eb7b79af037df649906b7d6991", "lt lv"),
    ModelPack("ku.tzf.gz", 36787158,
              "142e1985f19571e75761fecd7d40d27d67f6c21090e4245cdebbb28205b08ae8", "ku-Kurmanji ku-Sorani"),
    ModelPack("tt-ba.tzf.gz", 37754681,
              "3417ec872ce7cd9fff0935534a01d788d05b66d5c3e1b6c84f2b46d020442052", "tt ba"),
    ModelPack("mn.tzf.gz", 36715471,
              "4ad0c074a4996f2e7de27a96504b5967fb53dc218b1c701c7c7b34d87f50f295", "mn"),
    ModelPack("tg.tzf.gz", 36742394,
              "362f72d70df36b7c7dfeb78b440165d2c3035468dcb39eed0997aa371ebe2f69", "tg"),
    ModelPack("tk.tzf.gz", 36778359,
              "17c8a03f92f6a80f3d20536fea81b685b8fe801f7b2226c767cf0f27fb27c967", "tk"),
    ModelPack("am.tzf.gz", 36730123,
              "51a75b6df8bdc1b1d220015c5a9849499dfe63b8e1c59b7e9d4fa5777f6bb827", "am"),
    ModelPack("be.tzf.gz", 36771925,
              "550c75a2e67f7d9a8f9a294a30d174ea3d4e6823035ce7905581f034c406f744", "be"),
    ModelPack("bn.tzf.gz", 35834382,
              "acf676cdf33b97072f83224a5af7af105f1a4d86d7e448b6a4afc5d387cba791", "bn"),
)
BASE_MODEL = PACKS[0]
BY_LANGUAGE = {code: pack for pack in PACKS for code in pack.languages.split()}
LANGUAGE_LABELS = {
    "en": ("Английский", "English"),
    "ru": ("Русский", "Russian"),
    "uk": ("Украинский", "Ukrainian"),
    "es": ("Испанский", "Spanish"),
    "it": ("Итальянский", "Italian"),
    "pt": ("Португальский", "Portuguese"),
    "uz-Latn": ("Узбекский (латиница)", "Uzbek (Latin)"),
    "uz-Latin-Russian": ("Узбекский (смешанное письмо)", "Uzbek (mixed script)"),
    "uz-Cyrl": ("Узбекский (кириллица)", "Uzbek (Cyrillic)"),
    "fa": ("Персидский", "Persian"),
    "km": ("Кхмерский", "Khmer"),
    "ar": ("Арабский", "Arabic"),
    "ar-EG": ("Арабский (Египет)", "Arabic (Egypt)"),
    "ar-Levantine": ("Арабский (Левант)", "Arabic (Levant)"),
    "ar-Gulf": ("Арабский (Персидский залив)", "Arabic (Gulf)"),
    "ar-IQ": ("Арабский (Ирак)", "Arabic (Iraq)"),
    "ar-MA": ("Арабский (Марокко)", "Arabic (Morocco)"),
    "ar-DZ": ("Арабский (Алжир)", "Arabic (Algeria)"),
    "ar-TN": ("Арабский (Тунис)", "Arabic (Tunisia)"),
    "ar-LY": ("Арабский (Ливия)", "Arabic (Libya)"),
    "ar-SD": ("Арабский (Судан)", "Arabic (Sudan)"),
    "ar-YE": ("Арабский (Йемен)", "Arabic (Yemen)"),
    "ar-MR": ("Арабский (Мавритания)", "Arabic (Mauritania)"),
    "id": ("Индонезийский", "Indonesian"),
    "ms": ("Малайский", "Malay"),
    "fr": ("Французский", "French"),
    "de": ("Немецкий", "German"),
    "zh-Hans": ("Китайский (упрощённый)", "Chinese (Simplified)"),
    "zh-Hant": ("Китайский (традиционный)", "Chinese (Traditional)"),
    "tr": ("Турецкий", "Turkish"),
    "az": ("Азербайджанский", "Azerbaijani"),
    "hi": ("Хинди", "Hindi"),
    "hi-Deva": ("Хинди (только деванагари)", "Hindi (Devanagari only)"),
    "mr": ("Маратхи", "Marathi"),
    "mr-Deva": ("Маратхи (только деванагари)", "Marathi (Devanagari only)"),
    "ur": ("Урду", "Urdu"),
    "pl": ("Польский", "Polish"),
    "cs": ("Чешский", "Czech"),
    "sk": ("Словацкий", "Slovak"),
    "bg": ("Болгарский", "Bulgarian"),
    "sr": ("Сербский (кириллица)", "Serbian (Cyrillic)"),
    "sr_latn": ("Сербский (латиница)", "Serbian (Latin)"),
    "hr": ("Хорватский", "Croatian"),
    "bs": ("Боснийский", "Bosnian"),
    "sl": ("Словенский", "Slovenian"),
    "mk": ("Македонский", "Macedonian"),
    "ko": ("Корейский", "Korean"),
    "vi": ("Вьетнамский", "Vietnamese"),
    "nl": ("Нидерландский", "Dutch"),
    "sv": ("Шведский", "Swedish"),
    "no-Bokmål": ("Норвежский (букмол)", "Norwegian (Bokmål)"),
    "no-Nynorsk": ("Норвежский (нюнорск)", "Norwegian (Nynorsk)"),
    "da": ("Датский", "Danish"),
    "is": ("Исландский", "Icelandic"),
    "af": ("Африкаанс", "Afrikaans"),
    "ja": ("Японский", "Japanese"),
    "ja-Hira": ("Японский (хирагана)", "Japanese (Hiragana)"),
    "ja-Kana": ("Японский (катакана)", "Japanese (Katakana)"),
    "he": ("Иврит", "Hebrew"),
    "kk": ("Казахский", "Kazakh"),
    "ky": ("Кыргызский", "Kyrgyz"),
    "th": ("Тайский", "Thai"),
    "lo": ("Лаосский", "Lao"),
    "my": ("Бирманский", "Burmese"),
    "gu": ("Гуджарати", "Gujarati"),
    "bn": ("Бенгальский", "Bengali"),
    "pa": ("Пенджабский", "Punjabi"),
    "si": ("Сингальский", "Sinhala"),
    "or": ("Одиа", "Odia"),
    "as": ("Ассамский", "Assamese"),
    "ta": ("Тамильский", "Tamil"),
    "te": ("Телугу", "Telugu"),
    "kn": ("Каннада", "Kannada"),
    "ml": ("Малаялам", "Malayalam"),
    "hu": ("Венгерский", "Hungarian"),
    "fi": ("Финский", "Finnish"),
    "et": ("Эстонский", "Estonian"),
    "ro": ("Румынский", "Romanian"),
    "sq": ("Албанский", "Albanian"),
    "el": ("Греческий", "Greek"),
    "ka": ("Грузинский", "Georgian"),
    "hy": ("Армянский", "Armenian"),
    "yue": ("Кантонский", "Cantonese"),
    "lt": ("Литовский", "Lithuanian"),
    "lv": ("Латышский", "Latvian"),
    "ku-Kurmanji": ("Курдский (курманджи)", "Kurdish (Kurmanji)"),
    "ku-Sorani": ("Курдский (сорани)", "Kurdish (Sorani)"),
    "tt": ("Татарский", "Tatar"),
    "ba": ("Башкирский", "Bashkir"),
    "mn": ("Монгольский", "Mongolian"),
    "tg": ("Таджикский", "Tajik"),
    "tk": ("Туркменский", "Turkmen"),
    "am": ("Амхарский", "Amharic"),
    "be": ("Белорусский", "Belarusian"),
}


def language_label(code):
    return LANGUAGE_LABELS[code][interface_language() == "en"]


def ordered_languages():
    return sorted(BY_LANGUAGE, key=lambda code: language_label(code).casefold())


def installed(language):
    pack = BY_LANGUAGE[language]
    if pack == BASE_MODEL:
        return True
    try:
        return pack.path.stat().st_size == pack.size and pack.path.is_file()
    except OSError:
        return False


def model_path(language, assets):
    pack = BY_LANGUAGE[language]
    path = assets / pack.filename if pack == BASE_MODEL else pack.path
    if not path.is_file():
        raise RuntimeError(tr("Модель для языка «{language}» отсутствует.", language=language_label(language)))
    return path


def install_model(pack, source=None, progress=lambda value: None):
    """Copy or download a pack and make it available only after verification."""
    target = pack.path
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    digest = sha256()
    total = 0
    try:
        content = (source.open("rb") if source else
                   urlopen(Request(MODEL_SOURCE + pack.filename, headers={"User-Agent": "QuillPulse"}), timeout=30))
        with content, partial.open("xb") as destination:
            while chunk := content.read(256 * 1024):
                total += len(chunk)
                if total > pack.size:
                    raise ValueError(tr("Размер или контрольная сумма модели не совпали."))
                digest.update(chunk)
                destination.write(chunk)
                progress(total)
        if total != pack.size or digest.hexdigest() != pack.checksum:
            raise ValueError(tr("Размер или контрольная сумма модели не совпали."))
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
