"""How Horus addresses each person in a meeting: as a man or as a woman, and with which title.

Arabic says the listener's gender in almost every sentence spoken to one person, and getting it wrong in front of a
client's colleagues humiliates them (the founder, after the eighth and ninth live tests, 15 Dec 2026). Horus takes a
person's gender only from what states it, in this order: the person's own words (an introduction or a correction) or
the Horus team backstage; the meeting plan (an official biography, the invitation); the title in the name they joined
under (الدكتورة منى، Mrs); and last a first name that is never given to both (منى، أحمد; never نور). It never takes it
from a camera, a voice or a guess. When nothing states it, it is not known: Horus speaks to that person without singular
address and asks the room for a short round of introductions.

The forms Horus writes to one person (حضرتك، رأي حضرتك) are spelled the same for a man and a woman; the voice picks the
vowel, and in the eighth and ninth tests it picked it differently from one sentence to the next. `mark_address` writes
the vowel on those words (حضرتَك to a man, حضرتِك to a woman) before they reach the voice. A first measurement on the
meeting voice suggested it follows the mark; a second could not confirm it either way (15 Dec 2026), so the founder's
ear on a matched pair, and the live tests, are the check. Where the spelling itself differs (شايف، شايفة؛ معاك، معاكي)
the fast tier writes the right form and nothing depends on a mark.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from .brief import Person

GENDERS = ("male", "female")
FATHA, KASRA = "َ", "ِ"

# Where a person's gender came from, and how much it counts. A source replaces another of the same rank or lower.
BASIS_RANK = {"name": 1, "title": 1, "plan": 2, "own words": 3, "backstage": 3}
BASIS_TEXT = {
    "name": "the first name they joined under",
    "title": "the title in the name they joined under",
    "plan": "the meeting plan",
    "own words": "their own words in this meeting",
    "backstage": "the Horus team",
}
OBSERVER_ROLES = ("supervisor", "observer", "horus")


def gender_of(value: Any) -> Optional[str]:
    """"male", "female", or None for anything else (unknown, empty, a typo)."""
    v = str(value or "").strip().lower()
    if v in ("male", "m", "man", "masculine", "ذكر", "رجل"):
        return "male"
    if v in ("female", "f", "woman", "feminine", "أنثى", "انثى", "امرأة", "سيدة"):
        return "female"
    return None


# ---------------------------------------------------------------------- spelling, for comparing names
_MARKS = re.compile("[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_TOKEN = re.compile(r"[ء-غف-يٱ-ۓ]+|[A-Za-z]+")
_CLAUSE = re.compile(r"[،,.؟?!؛;:\n]")


def _ar(word: str) -> str:
    return _MARKS.sub("", word).translate(_FOLD)


def _lat(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", word.lower())  # Youssef, Yousef; Hassan, Hasan


def _key(word: str) -> str:
    return _lat(word) if word[:1].isascii() else _ar(word)


def name_tokens(text: Optional[str]) -> list[str]:
    """The words of a name or a sentence, folded for comparison: no vowel marks, one alef, ة as ه, Latin lower case."""
    return [_key(t) for t in _TOKEN.findall(_MARKS.sub("", text or ""))]


# ---------------------------------------------------------------------- given names
# Names whose gender is not in doubt in Egypt, with their usual Latin spellings. A name that is given to both, or to one
# in Egypt and the other elsewhere, goes in _EITHER and never decides anything. When in doubt a name is left out:
# leaving it out costs a short introduction, a wrong entry costs a person's dignity.
_MALE = """
محمد mohamed mohammed muhammad mohammad mohamad muhamad muhammed mohmed
أحمد ahmed ahmad
محمود mahmoud mahmud mahmood
مصطفى mostafa mustafa moustafa mustapha mostapha
علي ali aly
حسن hassan hasan
حسين hussein hussain husein hosein hossein hussien
حسني hosny husni
عمر omar omer
خالد khaled khalid
عمرو amr amro
يوسف youssef yousef yusuf youssif yousif yosef yusef
إبراهيم ibrahim ebrahim ibraheem
إسماعيل ismail esmail ismael
إسلام islam eslam
كريم karim kareem
طارق tarek tarik tariq
هشام hesham hisham
وليد walid waleed
شريف sherif sharif
هاني hany hani
سامح sameh
سامي samy sami
أيمن ayman aymen
أسامة osama usama ossama
عادل adel adil
عماد emad imad
عصام essam issam esam
حازم hazem hazim
حسام hossam hosam husam
تامر tamer
ياسر yasser yaser yasir
مجدي magdy magdi
مدحت medhat
مراد morad mourad murad
رامي ramy rami
باسم bassem basem basim
إيهاب ehab ihab
جمال gamal jamal
أشرف ashraf
ماجد maged majed majid
مينا
جرجس gerges girgis
شنودة shenouda
بيتر peter
جورج george georges
مايكل michael micheal
بولس boulos
مرقس morcos markos marcos
كيرلس kirollos kyrillos kerolos kirolos
ميخائيل mikhail
فادي fady fadi
رامز ramez
عاطف atef
عزت ezzat
سعيد saeed saied
سيد sayed sayyed
فتحي fathy fathi
صلاح salah
منير mounir monir munir
نبيل nabil nabeel
نادر nader
ناصر nasser naser
هيثم haitham haytham
وائل wael
زياد ziad ziyad zeyad
زكريا zakaria zakariya zakarya
أنس anas
بلال bilal belal
حمدي hamdy hamdi
شادي shady shadi
عمار ammar
مازن mazen
معتز moataz motaz mutaz moutaz
مؤمن moamen momen
هادي hady hadi
أكرم akram
أنور anwar
بهاء bahaa
جلال galal jalal
حاتم hatem hatim
حمادة hamada
رفعت refaat rifaat
سمير samir sameer
شوقي shawky shawki
صبري sabry sabri
طه taha
عاصم assem asem asim
فؤاد fouad fuad
كمال kamal
لطفي lotfy lotfi lutfi
ممدوح mamdouh
منصور mansour mansur
نصر nasr
هاشم hashem hashim
يحيى yahia yehia yahya yehya
يونس younes younis yunus
عثمان osman othman
سليمان soliman suleiman sulaiman
أدهم adham
آدم adam
مالك malek malik
سيف seif saif sayf
عبده abdo abdou
مختار mokhtar
رشاد rashad
رأفت raafat
فاروق farouk farouq faruq
فريد farid fareed
فهمي fahmy fahmi
قاسم kassem qasem qassem kasem
كامل kamel kamil
ماهر maher
محسن mohsen mohsin
نجيب naguib nagib najib
وجدي wagdy
ياسين yassin yasin yaseen
أمير amir ameer
علاء
john
james
david
robert
william
richard
thomas
daniel
paul
mark
andrew
stephen
steven
matthew
joseph
edward
henry
charles
kevin
simon
martin
patrick
"""

_FEMALE = """
فاطمة fatma fatima fatema fatmah
مريم mariam maryam mariem miriam meriam
منى mona muna mouna
نادية nadia nadya
هدى hoda huda
سارة sara sarah
ياسمين yasmin yasmine yasmeen jasmine
دينا dina
رانيا rania ranya
ريهام reham riham
رشا rasha
إيمان eman imane
أميرة amira ameera
سلمى salma
شيماء shaimaa shimaa shaima
آية aya ayah
نهى noha nuha
نهال nehal
هبة heba hiba
هالة hala
غادة ghada
داليا dalia dahlia
رحاب rehab
سماح samah
سحر sahar
عبير abeer abir
عزة azza
علا
مها maha
ميرفت mervat mirvat
نجلاء naglaa najlaa
نسرين nesrine nisreen nesreen nesrin
نيفين nevine nivin neveen nevin
هند hend hind
وفاء wafaa
ولاء walaa
يارا yara
لمياء lamia lamiaa lamya
ليلى laila leila layla leyla
لبنى lobna lubna
مروة marwa
منار manar
منة menna mennatallah
ميار mayar
نورا nora noura
نرمين nermin nermeen
هاجر hagar hajar
إسراء esraa israa
آلاء
أسماء asmaa asma
إنجي engy inji
بسمة basma
جيهان gihan jihan
حنان hanan
خديجة khadiga khadija
دعاء doaa duaa
رنا
رضوى radwa
زينب zeinab zaynab zainab
سهام siham seham
سهير soheir suhair
شيرين sherine shereen sherin shirin
عائشة aisha aysha
فريدة farida
كريمة karima
لينا lina
مي mai
ميرنا mirna merna
نادين nadine
نجوى nagwa najwa
سناء sanaa
إلهام elham ilham
أمل
أمينة amina
إيناس enas inas
تهاني tahani
جميلة gamila jamila
حبيبة habiba
رحمة rahma
سوزان suzan susan suzanne
شهد shahd
عفاف afaf
لميس lamis lamees
ماريان mariane marianne
مارينا marina
نشوى nashwa
نوال nawal
هويدا howaida huwaida
يسرا yousra yusra yosra
يمنى yomna yumna
ماري mary marie
كريستين christine
نانسي nancy
أماني amany amani
روان rawan
أحلام ahlam
كوثر kawthar kawsar
emma
anna
elizabeth
jennifer
jessica
laura
lisa
karen
linda
maria
julia
sophie
rachel
rebecca
catherine
katherine
emily
hannah
olivia
charlotte
victoria
helen
nicole
claire
alice
"""

# Given to both, or read both ways in Latin letters (Alaa is علاء, a man, or آلاء, a woman): never decide on these.
_EITHER = """
نور nour noor nur
رضا reda rida ridha
صفاء safaa safa
ضياء diaa dia
حكمت hekmat hikmat
عصمت esmat ismat
إحسان ehsan ihsan
زين zein zain zayn
وسام wessam wisam
صباح sabah
شمس shams
غدير ghadeer ghadir
سلام salam
جهاد gehad jihad
نجاح nagah najah
alaa ala
mina
rana
iman
amal
ola
marian
may
chris
alex
sam
jordan
"""

_NAMES: dict[str, tuple[str, Optional[str]]] = {}


def _load(block: str, gender: Optional[str]) -> None:
    for row in block.strip().splitlines():
        words = row.split()
        if not words:
            continue
        head = _key(words[0])
        for word in words:
            _NAMES[_key(word)] = (head, gender)


_load(_MALE, "male")
_load(_FEMALE, "female")
_load(_EITHER, None)  # last, so that a doubtful spelling overrides anything above


def _canon(token: str) -> str:
    return _NAMES.get(token, (token, None))[0]


# ---------------------------------------------------------------------- titles before a name
# The gender a title says (None: the same title for both). Keys are folded like name_tokens.
_TITLES: dict[str, Optional[str]] = {
    **{k: None for k in ("dr", "doctor", "eng", "engineer", "prof", "professor", "mx", "hon", "د", "م", "ا", "معالي", "سعاده", "سياده", "فخامه", "اللواء", "اللوا", "لواء", "العميد")},
    **{k: "male" for k in ("mr", "sir", "الدكتور", "دكتور", "الاستاذ", "استاذ", "المهندس", "مهندس", "باشمهندس", "السيد", "المستشار", "مستشار", "الوزير", "وزير", "السفير", "سفير", "الحاج", "الشيخ")},
    **{k: "female" for k in ("mrs", "ms", "miss", "madam", "mme", "lady", "الدكتوره", "دكتوره", "الاستاذه", "استاذه", "المهندسه", "مهندسه", "باشمهندسه", "السيده", "المستشاره", "مستشاره", "الوزيره", "وزيره", "السفيره", "سفيره", "الانسه", "انسه", "مدام", "الحاجه", "الشيخه")},
}


def _split_title(tokens: list[str]) -> tuple[list[str], Optional[str], bool]:
    """(the tokens after any titles, the gender the titles say, whether the titles contradict each other)."""
    said: set[str] = set()
    rest = list(tokens)
    while rest and rest[0] in _TITLES:
        g = _TITLES[rest.pop(0)]
        if g:
            said.add(g)
    if len(said) > 1:
        return rest, None, True
    return rest, (said.pop() if said else None), False


def _given_gender(token: str) -> Optional[str]:
    if token.startswith("عبد") or token.startswith("abd"):  # عبد الله، عبد الرحمن، Abdelrahman: always a man's name
        return "male"
    return _NAMES.get(token, (token, None))[1]


def from_shown_name(shown: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """The gender the name someone joined under states, and how: ("female", "title") for "الدكتورة منى",
    ("male", "name") for "Ahmed Fathy", (None, None) for "Nour", "iPhone" or a title and a name that disagree."""
    tokens = name_tokens(re.sub(r"\(.*?\)|\[.*?\]", " ", shown or ""))
    rest, by_title, clash = _split_title(tokens)
    if clash:
        return None, None
    by_name = _given_gender(rest[0]) if rest else None
    if by_title and by_name and by_title != by_name:
        return None, None
    if by_title:
        return by_title, "title"
    if by_name:
        return by_name, "name"
    return None, None


def _script(token: str) -> str:
    return "lat" if token[:1].isascii() else "ar"


def match_person(shown: Optional[str], people: Iterable[Person]) -> Optional[Person]:
    """The planned attendee a joining name belongs to: the same name, or the same first name when only one planned
    attendee has it and the family names do not disagree (a family name in the other script cannot disagree)."""
    raw = name_tokens(re.sub(r"\(.*?\)|\[.*?\]", " ", shown or ""))
    shown_tokens, _, _ = _split_title(raw)
    if not shown_tokens:
        return None
    s = [_canon(t) for t in shown_tokens]
    candidates = []
    for p in people:
        if (p.role or "") == "horus":
            continue
        own, _, _ = _split_title(name_tokens(p.name))
        if not own:
            continue
        c = [_canon(t) for t in own]
        if c == s:
            return p
        if c[0] != s[0]:
            continue
        if len(s) > 1 and len(c) > 1 and not set(s[1:]) & set(c[1:]) and _script(shown_tokens[1]) == _script(own[1]):
            continue  # منى أحمد is not منى خليل
        candidates.append(p)
    return candidates[0] if len(candidates) == 1 else None


# ---------------------------------------------------------------------- the vowel of address
# Words that end in the second-person ك and are spelled the same for a man and a woman. The forms that differ in
# writing (شايف، شايفة؛ معاك، معاكي؛ ليك، ليكي) are the fast tier's to write; these get their vowel here.
_ADDRESS_STEMS = frozenset(_ar(w) for w in """
حضرت سيادت سعادت جناب فخامت
رأي راي وقت شغل نفس كلام سؤال فكرت اقتراح ملاحظت ملاحظات تقييم دور إدارت فريق مكتب قطاع تجربت خبرت
اسم صفت وظيفت منصب عمل جهت رد إجابت تعليق إذن فضل عند من سامع شايف فاهم أشكر أسأل
""".split())
_ADDRESS_PREFIXES = ("وب", "ول", "وك", "فب", "فل", "و", "ف", "ب", "ل", "ك", "")
_AR_WORD = re.compile(r"[ء-غف-يٱ-ۓ]+")


def _address_word(word: str) -> bool:
    if len(word) < 3 or not word.endswith("ك"):
        return False
    core = word[:-1]
    return any(core.startswith(p) and _ar(core[len(p):]) in _ADDRESS_STEMS for p in _ADDRESS_PREFIXES)


def mark_address(text: str, gender: Optional[str]) -> str:
    """Write the vowel of address on the words that need it: حضرتَك to a man, حضرتِك to a woman. Words already marked
    are left as they are; nothing changes when the gender is not known."""
    if gender not in GENDERS or not text:
        return text
    mark = FATHA if gender == "male" else KASRA
    return _AR_WORD.sub(lambda m: m.group(0)[:-1] + mark + "ك" if _address_word(m.group(0)) else m.group(0), text)


# Without its vowels the voice reads a word the formal way: حضرتك came out as the formal ḥaḍratak where Egyptian says
# ḥaḍritak, and حورس as Ḥawras where the name is Ḥūrus (the founder, after the tenth live test, 15 Dec 2026). These
# words reach the voice with the vowels of their Egyptian reading; what Horus said is recorded as it was written.
_LETTERS = "ء-غف-يٱ-ۓ"
_VOWELS = "\u064b-\u065f\u0670"
_PROCLITIC = "(?:وب|ول|وك|فب|فل|و|ف|ب|ل|ك)?"
_HADRIT = re.compile(f"(?<![{_LETTERS}{_VOWELS}])({_PROCLITIC})حضرت(?=[{FATHA}{KASRA}]?ك(?![{_LETTERS}{_VOWELS}]))")
_HORUS = re.compile(f"(?<![{_LETTERS}{_VOWELS}])({_PROCLITIC})حورس(?![{_LETTERS}{_VOWELS}])")


def egyptian_reading(text: str) -> str:
    """The vowels of the Egyptian reading, written on the words the voice otherwise reads the formal way: حَضْرِتك
    (ḥaḍrit-, whoever is addressed; the vowel before the final ك is mark_address's) and حُورُس (Ḥūrus)."""
    if not text:
        return text
    text = _HADRIT.sub(lambda m: m.group(1) + "حَضْرِت", text)
    return _HORUS.sub(lambda m: m.group(1) + "حُورُس", text)


# A title is taken only from what was said: in the tenth live test the fast tier noted «أستاذ يوسف» as the founder's
# own words, though they had given no title (15 Dec 2026). باشمهندس is the spoken form of المهندس, and the word of
# protocol before a rank (معالي الوزير، سيادة اللواء) follows from the rank and need not be said.
_TITLE_ROOTS = tuple(_ar(w) for w in """
أستاذ دكتور مهندس بروفيسور لواء عميد عقيد مقدم رائد فريق مستشار سفير وزير محافظ رئيس مدير نائب وكيل شيخ قاضي
""".split())
_PROTOCOL = frozenset(_ar(w) for w in "معالي سيادة سعادة فخامة حضرة".split())


def unsaid_titles(address: Optional[str], said: str) -> list[str]:
    """The title words in `address` that `said` (the words heard, and whatever else states the person's title) does
    not give."""
    heard = _ar(said or "")
    unsaid = []
    for word in (address or "").split():
        w = _ar(word.strip("،,.؟?!:;()«»\"'"))
        if not w or w in _PROTOCOL:
            continue
        root = next((r for r in _TITLE_ROOTS if r in w), None)
        if root and root not in heard:
            unsaid.append(word)
    return unsaid


def has_address(text: str) -> bool:
    """Whether the text speaks to one person in a way whose sound depends on their gender."""
    return any(_address_word(m.group(0)) for m in _AR_WORD.finditer(text or ""))


# ---------------------------------------------------------------------- the people in the room
@dataclass
class Addressee:
    pid: str
    shown: Optional[str] = None  # the name they joined under
    said: Optional[str] = None  # the name they gave in the meeting, when it is not the one they joined under
    person: Optional[Person] = None  # the planned attendee it matched
    gender: Optional[str] = None
    form: Optional[str] = None  # the title and name to address them by
    title: Optional[str] = None  # their position
    basis: Optional[str] = None  # where the gender came from (BASIS_TEXT)

    @property
    def label(self) -> str:
        return (self.person.name if self.person else None) or self.said or self.shown or "a participant"

    @property
    def role(self) -> str:
        return (self.person.role if self.person else None) or "stakeholder"

    def to_dict(self) -> dict:
        return {"id": self.pid, "name": self.label, "shown": self.shown, "said": self.said, "gender": self.gender, "address": self.form, "title": self.title, "basis": self.basis, "planned": self.person is not None}


class Roster:
    """Who is in the room and how Horus addresses each of them. Fed by the joins (the name each person joined under),
    the meeting plan, the fast tier's note_person calls and the Horus team's notes."""

    def __init__(self, people: list[Person], speakers: Any) -> None:
        self.people = people
        self.speakers = speakers
        self.entries: dict[str, Addressee] = {}
        self.addressing: Optional[str] = None  # who the current response turned to by name

    # ------------------------------------------------------------------ joining
    def entry(self, pid: str) -> Addressee:
        e = self.entries.get(pid)
        if e is None:
            p = self.speakers.participants.get(pid)
            e = self.entries[pid] = Addressee(pid=pid)
            self._resolve(e, getattr(p, "name", None))
        elif e.shown is None:
            p = self.speakers.participants.get(pid)
            if getattr(p, "name", None):
                self._resolve(e, p.name)
        return e

    def join(self, pid: str, shown: Optional[str]) -> Addressee:
        e = self.entries.get(pid)
        if e is None or (shown and shown != e.shown):
            e = self.entries.setdefault(pid, Addressee(pid=pid))
            self._resolve(e, shown)
        return e

    def _resolve(self, e: Addressee, shown: Optional[str]) -> None:
        e.shown = shown or e.shown
        if e.person is None:
            e.person = match_person(e.shown, self.people)
        if e.person is not None:
            e.form = e.form or e.person.address
            e.title = e.title or e.person.title
            if e.person.gender and BASIS_RANK["plan"] >= BASIS_RANK.get(e.basis or "", 0):
                e.gender, e.basis = e.person.gender, "plan"
        if e.gender is None:
            gender, basis = from_shown_name(e.shown)
            if gender:
                e.gender, e.basis = gender, basis

    # ------------------------------------------------------------------ who is here
    def present(self) -> list[Addressee]:
        return [self.entry(p.id) for p in self.speakers.humans()]

    def principal(self) -> Optional[Addressee]:
        """The one person Horus speaks with: the only person present who is not an observer, or the only person present."""
        here = self.present()
        speaking = [e for e in here if e.role not in OBSERVER_ROLES]
        if len(speaking) == 1:
            return speaking[0]
        return here[0] if len(here) == 1 else None

    def unknown(self) -> list[Addressee]:
        return [e for e in self.present() if e.gender is None and e.role not in OBSERVER_ROLES]

    # ------------------------------------------------------------------ changes
    def find(self, who: Optional[str]) -> tuple[Optional[Addressee], Optional[Person]]:
        """The person present that `who` (a participant id, a name, a form of address or a stakeholder id) names, or,
        when they are not here yet, the planned attendee it names."""
        who = (who or "").strip()
        if not who:
            return None, None
        if who in self.entries:
            return self.entries[who], None
        planned = [p for p in self.people if p.stakeholder and p.stakeholder == who]
        here = self.present()
        if planned:
            hits = [e for e in here if e.person is planned[0]]
            return (hits[0] if hits else None), planned[0]
        wanted, _, _ = _split_title(name_tokens(who))
        if not wanted:
            return None, None
        w = [_canon(t) for t in wanted]

        def names(e: Addressee) -> list[list[str]]:
            out = []
            for text in (e.shown, e.said, e.person.name if e.person else None, e.form):
                own, _, _ = _split_title(name_tokens(text))
                if own:
                    out.append([_canon(t) for t in own])
            return out

        hits = [e for e in here if any(n[: len(w)] == w or (len(w) == 1 and n[0] == w[0]) for n in names(e))]
        if len(hits) == 1:
            return hits[0], hits[0].person
        if not hits:
            person = match_person(who, self.people)
            return None, person
        return None, None

    def update(self, who: Optional[str], gender: Optional[str] = None, form: Optional[str] = None, title: Optional[str] = None, basis: str = "own words", speaker: Optional[str] = None, about_self: bool = False) -> tuple[Optional[Addressee], Optional[Person]]:
        """Record how a person is addressed. With `about_self`, or with no `who`, it is `speaker` (the participant who
        just spoke, talking about themselves; `who` is then the name they gave), or the only person present. Otherwise
        `who` names them. Returns the person present that changed, and the planned attendee it concerns."""
        gender = gender_of(gender)
        who = (who or "").strip() or None
        if about_self or who is None:
            here = self.present()
            e = next((h for h in here if h.pid == speaker), None) if speaker else None
            if e is None and len(here) == 1:
                e = here[0]
            if e is None:
                return None, None
            if who and e.person is None:
                e.said = who
                e.person = match_person(who, self.people)
                if e.person is not None:
                    e.form = e.form or e.person.address
                    e.title = e.title or e.person.title
            person = e.person
        else:
            e, person = self.find(who)
        if e is None and person is None:
            return None, None
        rank = BASIS_RANK.get(basis, 3)
        if person is not None and e is None:  # not in the room yet: the plan carries it to their join
            if gender and (person.gender is None or rank >= BASIS_RANK["plan"]):
                person.gender = gender
            if form:
                person.address = form
            if title:
                person.title = title
            return None, person
        assert e is not None
        if gender and (e.gender is None or rank >= BASIS_RANK.get(e.basis or "", 0)):
            e.gender, e.basis = gender, basis
        if form:
            e.form = form
        if title:
            e.title = title
        return e, e.person

    # ------------------------------------------------------------------ speaking to them
    def _vocative(self, text: str, here: list[Addressee]) -> Optional[Addressee]:
        """The person a sentence turns to by name: يا دكتورة منى، ...; or دكتورة منى، at the start."""
        found: set[str] = set()
        for i, clause in enumerate(_CLAUSE.split(text or "")):
            toks = name_tokens(clause)
            starts = [j + 1 for j, t in enumerate(toks) if t == "يا"]
            if i == 0 and toks:
                starts.append(0)
            for start in starts:
                rest = toks[start:]
                if not rest:
                    continue
                after_title, _, _ = _split_title(rest)
                for e in here:
                    forms = [name_tokens(f) for f in (e.form, e.person.address if e.person else None) if f]
                    forms += [f[1:] for f in forms if f and f[0].startswith("ال")] + [[f[0][2:]] + f[1:] for f in forms if f and f[0].startswith("ال")]
                    given = set()
                    for text_name in (e.shown, e.said, e.person.name if e.person else None):
                        own, _, _ = _split_title(name_tokens(text_name))
                        if own:
                            given.add(_canon(own[0]))
                    by_form = any(f and rest[: len(f)] == f and (start > 0 or len(rest) <= len(f)) for f in forms)
                    by_name = bool(after_title) and _canon(after_title[0]) in given and (start > 0 or len(after_title) <= 2)
                    if by_form or by_name:
                        found.add(e.pid)
        if len(found) == 1:
            return self.entries.get(found.pop())
        return None

    def gender_for(self, text: str, last_speaker: Optional[str] = None) -> Optional[str]:
        """The gender of the person a sentence Horus is about to speak is addressed to, or None when it cannot be told:
        the person it names, the person this response turned to, the person who spoke last, the one person Horus is
        speaking with, or the gender everyone present shares."""
        here = self.present()
        if not here:
            return None
        named = self._vocative(text, here)
        if named is not None:
            self.addressing = named.pid
            return named.gender
        ids = {e.pid: e for e in here}
        if self.addressing in ids:
            return ids[self.addressing].gender
        if last_speaker in ids:
            return ids[last_speaker].gender
        one = self.principal()
        if one is not None:
            return one.gender
        genders = {e.gender for e in here if e.role not in OBSERVER_ROLES}
        return genders.pop() if len(genders) == 1 else None

    def heard_someone(self) -> None:
        """A participant spoke: the next response starts with nobody named yet."""
        self.addressing = None

    # ------------------------------------------------------------------ telling the fast tier
    def describe(self, e: Addressee) -> str:
        shown = f' (joined as "{e.shown}")' if e.shown and e.person is not None and name_tokens(e.shown) != name_tokens(e.person.name) else ""
        who = e.label if e.person is not None or not e.shown else f'"{e.shown}"'
        title = f", {e.title}" if e.title else ""
        if e.gender == "male":
            how = "address as a man, with masculine forms"
        elif e.gender == "female":
            how = "address as a woman, with feminine forms"
        else:
            how = "gender not known: no singular address to this person until they are introduced"
        form = f"; address as {e.form}" if e.form else ""
        basis = f" (from {BASIS_TEXT.get(e.basis or '', e.basis)})" if e.gender and e.basis else ""
        role = f"; {e.role}" if e.role in ("supervisor", "observer") else ""
        return f"- {who}{shown}{title}{role}: {how}{form}{basis}"

    def summary(self) -> str:
        here = self.present()
        if not here:
            return "Nobody else is in the room yet."
        return "\n".join(self.describe(e) for e in here)

    def snapshot(self) -> list[dict]:
        return [e.to_dict() for e in self.present()]
