"""JSON repository, abstract services and polymorphic menu routing."""
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from .domain import Course, CourseGroup, Lecture, LectureFile, FAQItem, Regulation, RegulationCategory


@dataclass(frozen=True)
class MenuItem:
    label: str
    action: str


class ContentRepository:
    def __init__(self, filename):
        data = json.loads(Path(filename).read_text(encoding='utf-8'))
        self.term = data['term']
        definitions = [('courses', Course), ('groups', CourseGroup), ('lectures', Lecture),
                       ('files', LectureFile), ('faqs', FAQItem), ('regulations', Regulation),
                       ('categories', RegulationCategory)]
        for name, cls in definitions:
            items = {}
            for row in data[name]:
                obj = cls(**row)
                if not re.fullmatch(r'[A-Za-z0-9_-]{1,24}', obj.id) or obj.id in items:
                    raise ValueError(f'Invalid/duplicate id in {name}: {obj.id}')
                items[obj.id] = obj
            setattr(self, name, items)
        for collection, field, parents in [(self.groups, 'course_id', self.courses),
                                           (self.lectures, 'group_id', self.groups),
                                           (self.files, 'lecture_id', self.lectures)]:
            for obj in collection.values():
                if getattr(obj, field) not in parents:
                    raise ValueError(f'Broken reference: {obj.id}')
        for category in self.categories.values():
            if any(rid not in self.regulations for rid in category.regulation_ids):
                raise ValueError(f'Broken regulation reference: {category.id}')

    def local_file(self, item, root):
        root = Path(root).resolve()
        path = (root / item.path).resolve()
        if not item.path or not path.is_relative_to(root) or path.suffix.lower() not in ('.pdf', '.ppt', '.pptx'):
            raise ValueError('مسار ملف غير صالح.')
        if not path.is_file():
            raise FileNotFoundError('ملف المحاضرة لم يُضف بعد.')
        return path


class BotService(ABC):
    def __init__(self, repository):
        self.repository = repository

    @abstractmethod
    def menu_items(self):
        raise NotImplementedError


class CourseService(BotService):
    def menu_items(self):
        return [MenuItem(c.title, f'course:{c.id}') for c in self.repository.courses.values()]


class FAQService(BotService):
    def menu_items(self):
        return [MenuItem(f.question, f'faq:{f.id}') for f in self.repository.faqs.values()]


class RegulationService(BotService):
    def menu_items(self):
        return [MenuItem(c.title, f'category:{c.id}') for c in self.repository.categories.values()]


class ServiceRouter:
    def __init__(self, services):
        self._services = dict(services)

    def menu_for(self, name):
        return self._services[name].menu_items()
