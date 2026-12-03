"""Domain objects: independent of Telegram and network access."""
from dataclasses import dataclass
from math import isfinite


def number(value):
    if isinstance(value, bool):
        raise ValueError('أدخل رقمًا صالحًا.')
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('أدخل أرقامًا فقط.') from exc
    if not isfinite(value):
        raise ValueError('القيم غير المنتهية غير مقبولة.')
    return value


DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩٫', '0123456789.')


def parse_count(text):
    text = text.translate(DIGITS).strip()
    if not text.isdecimal() or not 1 <= int(text) <= 100:
        raise ValueError('أدخل عددًا صحيحًا من 1 إلى 100.')
    return int(text)


def parse_values(text, count, kind):
    parts = text.translate(DIGITS).replace('،', ',').split(',')
    if len(parts) != count or any(not p.strip() for p in parts):
        raise ValueError(f'أدخل {count} قيمة بالضبط، مفصولة بفواصل.')
    values = [number(p.strip()) for p in parts]
    if kind == 'grades' and any(not 0 <= n <= 100 for n in values):
        raise ValueError('كل درجة يجب أن تكون من 0 إلى 100.')
    if kind == 'units' and any(not 0 < n <= 100 for n in values):
        raise ValueError('كل وحدة يجب أن تكون أكبر من صفر وحتى 100.')
    if kind not in ('grades', 'units'):
        raise ValueError('Unknown input kind')
    return values


@dataclass(frozen=True)
class GradeEntry:
    grade: float
    units: float

    def __post_init__(self):
        grade, units = number(self.grade), number(self.units)
        if not 0 <= grade <= 100 or not 0 < units <= 100:
            raise ValueError('درجة أو وحدات غير صالحة.')
        object.__setattr__(self, 'grade', grade)
        object.__setattr__(self, 'units', units)


class GPASession:
    """Composition: this session creates and owns its grade entries."""
    def __init__(self, count):
        if type(count) is not int or not 1 <= count <= 100:
            raise ValueError('عدد مواد غير صالح.')
        self._count = count
        self._entries = []

    @property
    def entries(self):
        return tuple(self._entries)

    @property
    def complete(self):
        return len(self._entries) == self._count

    def add_entry(self, grade, units):
        if self.complete:
            raise ValueError('اكتمل عدد المواد.')
        self._entries.append(GradeEntry(grade, units))


class GradeScale:
    def __init__(self, data):
        self.verified = bool(data.get('verified', False))
        self.source = data.get('source', '')
        self.bands = tuple((number(b['minimum']), str(b['letter']), number(b['points'])) for b in data['bands'])
        if not self.bands or self.bands[-1][0] != 0:
            raise ValueError('جدول التقديرات يجب أن يغطي الصفر.')
        if any(not 0 <= low <= 100 or not 0 <= pts <= 4 for low, _, pts in self.bands):
            raise ValueError('قيم جدول التقديرات غير صالحة.')
        for a, b in zip(self.bands, self.bands[1:]):
            if a[0] <= b[0] or a[2] < b[2]:
                raise ValueError('ترتيب جدول التقديرات غير صالح.')

    def info(self, grade):
        grade = number(grade)
        if not 0 <= grade <= 100:
            raise ValueError('درجة غير صالحة.')
        return next((letter, points) for low, letter, points in self.bands if grade >= low)


@dataclass(frozen=True)
class GPAResult:
    gpa: float
    total_units: float


class GPACalculator:
    def __init__(self, scale):
        self._scale = scale

    def calculate(self, session):
        if not session.complete:
            raise ValueError('لم تكتمل بيانات المواد.')
        units = sum(e.units for e in session.entries)
        points = sum(self._scale.info(e.grade)[1] * e.units for e in session.entries)
        return GPAResult(points / units, units)


@dataclass(frozen=True)
class Course:
    id: str
    title: str


@dataclass(frozen=True)
class CourseGroup:
    id: str
    course_id: str
    title: str


@dataclass(frozen=True)
class Lecture:
    id: str
    group_id: str
    title: str


@dataclass(frozen=True)
class LectureFile:
    id: str
    lecture_id: str
    title: str
    path: str = ''
    telegram_file_id: str = ''


@dataclass(frozen=True)
class FAQItem:
    id: str
    question: str
    answer: str
    source: str = ''
    updated: str = ''


@dataclass(frozen=True)
class Regulation:
    id: str
    title: str
    text: str
    article: str = ''
    explanation: str = ''
    source: str = ''


@dataclass(frozen=True)
class RegulationCategory:
    """Aggregation: references independent regulations, possibly shared."""
    id: str
    title: str
    regulation_ids: tuple
