# توثيق OOP وUML المختصر

| المبدأ | التطبيق |
|---|---|
| Encapsulation | GPASession يدير `_entries` ويعيد tuple، والإدخال عبر add_entry |
| Abstraction | BotService يرث ABC ويعرّف menu_items كدالة مجردة |
| Inheritance | CourseService وFAQService وRegulationService ترث BotService |
| Polymorphism | ServiceRouter يستدعي menu_items دون تحديد التنفيذ الفعلي |
| Association | الخدمات ترتبط بـContentRepository وتقرأ كياناته |
| Aggregation | RegulationCategory يحفظ معرّفات لوائح مستقلة وقابلة للمشاركة |
| Composition | GPASession ينشئ GradeEntry لكل إدخال ولا يشاركها بين الجلسات |

`_entries` اصطلاح خصوصية في Python وليس حاجزًا أمنيًا. Composition ملكية منطقية وليست وعدًا بتوقيت تحرير الذاكرة. تمثيل Aggregation بواسطة معرّفات يحتاج حلّ المعرّفات من المستودع.

```mermaid
classDiagram
  direction TB
  class BotService {
    <<abstract>>
    +menu_items()
  }
  BotService <|-- CourseService
  BotService <|-- FAQService
  BotService <|-- RegulationService
  ServiceRouter --> BotService
  BotService --> ContentRepository
  GPASession "1" *-- "0..*" GradeEntry
  GPACalculator --> GradeScale
  GPACalculator ..> GPASession
  RegulationCategory "0..*" o-- "0..*" Regulation
```

Use Cases: تصفح المحتوى، تنزيل ملف، عرض FAQ، عرض مادة لائحة، شرح اختياري، حساب المعدل، عرض التقديرات.

- حساب المعدل «include» التحقق من المدخلات.
- عرض شرح مبسط «extend» عرض مادة لائحة (الشرط: توفر الشرح وطلبه).
- الطالب هو Actor الوحيد. لا توجد لوحة إدارة.

```mermaid
stateDiagram-v2
  [*] --> COUNT
  COUNT --> SCORES: عدد صحيح
  SCORES --> UNITS: درجات صحيحة
  UNITS --> [*]: نتيجة ومسح المدخلات
  COUNT --> COUNT: خطأ
  SCORES --> SCORES: خطأ
  UNITS --> UNITS: خطأ
  COUNT --> [*]: إلغاء
  SCORES --> [*]: إلغاء
  UNITS --> [*]: إلغاء
```

تعديلات تنفيذية عن التقرير: اسم دالة الاستعلام هو GradeScale.info بدل points_for لإرجاع التقدير والنقاط معًا؛ مجموعات المحتوى تُحمّل من JSON؛ فرض حد تشغيلي 100 مادة و100 وحدة لكل مادة؛ تقسيم القوائم إلى صفحات؛ لا يُعاد استخدام التوكن السابق.
