"""Telegram adapter. Only this module depends on python-telegram-bot."""
import logging
from contextlib import suppress
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, BotCommand
from telegram.error import TelegramError, TimedOut
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, ConversationHandler, filters
from .domain import parse_count, parse_values, GPASession, GPACalculator
from .content import MenuItem, ServiceRouter, CourseService, FAQService, RegulationService

COURSES, FAQ, RULES, GPA, GRADES = '📚 المقررات', '❓ الأسئلة الشائعة', '📖 اللوائح', '🎓 حساب المعدل', '📊 جدول التقديرات'
CANCEL, HOME = '❌ إلغاء', '🏠 الرئيسية'
MAIN = ReplyKeyboardMarkup([[COURSES, FAQ], [RULES, GRADES], [GPA]], resize_keyboard=True)
DURING = ReplyKeyboardMarkup([[CANCEL, HOME]], resize_keyboard=True)
COUNT, SCORES, UNITS = range(3)
NAV = [COURSES, FAQ, RULES, GPA, GRADES, CANCEL, HOME]
TEXT = filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND & ~filters.Text(NAV)


class AcademyBot:
    def __init__(self, repository, scale, materials):
        self.repo, self.scale, self.materials = repository, scale, Path(materials)
        self.calculator = GPACalculator(scale)
        self.router = ServiceRouter({'courses': CourseService(repository), 'faqs': FAQService(repository), 'rules': RegulationService(repository)})

    @staticmethod
    def clear(context):
        context.user_data.pop('gpa', None)

    async def send_text(self, message, text, markup=None):
        # Conservative UTF-16 budget, including Arabic/emoji; no parse mode.
        chunks, current, size = [], [], 0
        for char in text:
            units = len(char.encode('utf-16-le')) // 2
            if size + units > 3500:
                chunks.append(''.join(current))
                current, size = [], 0
            current.append(char)
            size += units
        chunks.append(''.join(current))
        for i, chunk in enumerate(chunks):
            await message.reply_text(chunk or 'لا يوجد محتوى.', reply_markup=markup if i == len(chunks)-1 else None)

    async def menu(self, message, title, items, back='home', page=0, route=None):
        page_size = 8
        last = max(0, (len(items)-1)//page_size)
        page = min(max(page, 0), last)
        rows = [[InlineKeyboardButton(item.label, callback_data=item.action)] for item in items[page*page_size:(page+1)*page_size]]
        if route and last:
            navigation = []
            if page:
                navigation.append(InlineKeyboardButton('السابق', callback_data=f'{route}~{page-1}'))
            if page < last:
                navigation.append(InlineKeyboardButton('التالي', callback_data=f'{route}~{page+1}'))
            rows.append(navigation)
        rows.append([InlineKeyboardButton('🔙 رجوع', callback_data=back)])
        await self.send_text(message, title + ('\nلا توجد عناصر حتى الآن.' if not items and route else ''), InlineKeyboardMarkup(rows))

    async def home(self, update, context):
        if update.effective_chat.type != 'private':
            await update.effective_message.reply_text('استخدم البوت في محادثة خاصة.')
            return ConversationHandler.END
        self.clear(context)
        await update.effective_message.reply_text(f'أهلاً بك في مساعد طلبة الأكاديمية.\n{self.repo.term}\nاختر خدمة من القائمة.\n/help للمساعدة.', reply_markup=MAIN)
        return ConversationHandler.END

    async def cancel(self, update, context):
        self.clear(context)
        await update.effective_message.reply_text('تم إنهاء العملية ومسح مدخلاتها.', reply_markup=MAIN)
        return ConversationHandler.END

    async def help(self, update, context):
        await update.effective_message.reply_text('القوائم تعرض المحتوى المضاف بواسطة مسؤول المشروع.\n/gpa حساب المعدل\n/courses المقررات\n/faq الأسئلة\n/rules اللوائح\n/grades التقديرات\n/cancel إلغاء\n/start الرئيسية\nأثناء الحساب استخدم فاصلة بين الأرقام مثل: 80، 75، 90.\nالجلسات مؤقتة وتُفقد عند إعادة تشغيل البوت.')

    async def navigate(self, update, context):
        if update.effective_chat.type != 'private':
            return await self.home(update, context)
        self.clear(context)
        text = update.effective_message.text.split('@')[0]
        route = {COURSES:'courses', FAQ:'faqs', RULES:'rules', GRADES:'grades', '/courses':'courses', '/faq':'faqs', '/rules':'rules', '/grades':'grades'}.get(text, 'home')
        await self.show(update.effective_message, route)
        return ConversationHandler.END

    async def show(self, message, route, page=0):
        if route == 'home':
            await message.reply_text('اختر خدمة:', reply_markup=MAIN)
        elif route in ('courses', 'faqs', 'rules'):
            title = {'courses':'اختر المقرر:', 'faqs':'اختر السؤال:', 'rules':'اختر تصنيف اللائحة:'}[route]
            await self.menu(message, title, self.router.menu_for(route), route=route, page=page)
        elif route == 'grades':
            rows = ['جدول التقديرات:']
            if not self.scale.verified:
                rows.append('⚠️ جدول تجريبي من النموذج الأولي؛ لم يُعتمد رسميًا.')
            upper = None
            for low, letter, points in self.scale.bands:
                interval = f'{low:g} إلى 100' if upper is None else f'{low:g} إلى أقل من {upper:g}'
                rows.append(f'{interval}: {letter} = {points:g}')
                upper = low
            rows.append('المصدر: ' + (self.scale.source or 'لم يحدد'))
            await self.send_text(message, '\n'.join(rows), MAIN)
        else:
            kind, key = route.split(':', 1)
            if kind == 'course':
                course = self.repo.courses[key]
                items = [MenuItem(g.title, f'group:{g.id}') for g in self.repo.groups.values() if g.course_id == key]
                await self.menu(message, course.title + '\nاختر المجموعة:', items, 'courses', page, route)
            elif kind == 'group':
                group = self.repo.groups[key]
                items = [MenuItem(l.title, f'lecture:{l.id}') for l in self.repo.lectures.values() if l.group_id == key]
                await self.menu(message, 'اختر المحاضرة:', items, f'course:{group.course_id}', page, route)
            elif kind == 'lecture':
                lecture = self.repo.lectures[key]
                items = [MenuItem(f.title, f'file:{f.id}') for f in self.repo.files.values() if f.lecture_id == key]
                await self.menu(message, lecture.title, items, f'group:{lecture.group_id}', page, route)
            elif kind == 'file':
                item = self.repo.files[key]
                keyboard = InlineKeyboardMarkup([[InlineKeyboardButton('🔙 ملفات المحاضرة', callback_data=f'lecture:{item.lecture_id}')]])
                status = await message.reply_text('⏳ جارٍ إرسال الملف...')
                try:
                    if item.telegram_file_id:
                        await message.reply_document(item.telegram_file_id, reply_markup=keyboard, read_timeout=120)
                    else:
                        path = self.repo.local_file(item, self.materials)
                        with path.open('rb') as document:
                            await message.reply_document(document, filename=path.name, reply_markup=keyboard,
                                                         write_timeout=120, read_timeout=120)
                except TimedOut:
                    logging.getLogger(__name__).warning('Document send timed out; delivery status unknown')
                    await message.reply_text('انتهت مهلة انتظار تأكيد إرسال الملف. تحقق من المحادثة؛ قد يكون الملف وصلك بالفعل.', reply_markup=keyboard)
                except (OSError, ValueError, TelegramError) as exc:
                    logging.getLogger(__name__).warning('Document send failed: %s', type(exc).__name__)
                    await message.reply_text('تعذر إرسال الملف. قد لا يكون قد أضيف بعد أو حدث خطأ اتصال. جرّب لاحقًا.', reply_markup=keyboard)
                finally:
                    with suppress(TelegramError):
                        await status.delete()
            elif kind == 'faq':
                item = self.repo.faqs[key]
                await self.menu(message, f'{item.question}\n\n{item.answer}\n\nالمصدر: {item.source or "لم يحدد"}\nآخر تحديث: {item.updated or "لم يحدد"}', [], 'faqs')
            elif kind == 'category':
                category = self.repo.categories[key]
                if len(category.regulation_ids) == 1:
                    await self.show(message, f'rule:{key}:{category.regulation_ids[0]}')
                    return
                items = [MenuItem(self.repo.regulations[r].title, f'rule:{key}:{r}') for r in category.regulation_ids]
                await self.menu(message, category.title, items, 'rules', page, route)
            elif kind in ('rule', 'explain'):
                category_id, regulation_id = key.split(':', 1)
                category = self.repo.categories[category_id]
                if regulation_id not in category.regulation_ids:
                    raise KeyError(regulation_id)
                item = self.repo.regulations[regulation_id]
                if kind == 'rule':
                    body = f'{item.title}\nالمادة: {item.article or "غير محددة"}\n\n{item.text}\n\nالمصدر: {item.source or "غير مضاف"}'
                    items = [MenuItem('💡 شرح مبسط', f'explain:{key}')] if item.explanation else []
                    back = 'rules' if len(category.regulation_ids) == 1 else f'category:{category_id}'
                    await self.menu(message, body, items, back)
                else:
                    await self.menu(message, 'شرح مبسط — ليس النص الرسمي:\n\n' + item.explanation, [], f'rule:{key}')
            else:
                raise ValueError('Unknown route')

    async def callback(self, update, context):
        query = update.callback_query
        await query.answer()
        if update.effective_chat.type != 'private':
            return
        if 'gpa' in context.user_data:
            await query.message.reply_text('أكمل الحساب أو اضغط إلغاء قبل استخدام القوائم السابقة.')
            return
        try:
            parts = query.data.rsplit('~', 1)
            await self.show(query.message, parts[0], int(parts[1]) if len(parts) == 2 else 0)
        except (KeyError, ValueError, TypeError):
            await query.message.reply_text('هذا الاختيار لم يعد متاحًا. ابدأ من /start.', reply_markup=MAIN)

    async def gpa_start(self, update, context):
        self.clear(context)
        context.user_data['gpa'] = {}
        note = '' if self.scale.verified else '\n⚠️ الحساب يستخدم جدولًا تجريبيًا غير معتمد بعد.'
        await update.effective_message.reply_text('كم مادة؟ أدخل عددًا صحيحًا من 1 إلى 4.' + note, reply_markup=DURING)
        return COUNT

    async def count(self, update, context):
        try:
            count = parse_count(update.message.text)
        except ValueError as exc:
            await update.message.reply_text(str(exc))
            return COUNT
        context.user_data['gpa'] = {'count': count}
        await update.message.reply_text(f'أدخل درجات المواد وعددها {count} مفصولة بفواصل. مثال: 80، 75، 90')
        return SCORES

    async def scores(self, update, context):
        state = context.user_data['gpa']
        try:
            grades = parse_values(update.message.text, state['count'], 'grades')
        except ValueError as exc:
            await update.message.reply_text(str(exc))
            return SCORES
        state['grades'] = grades
        await update.message.reply_text(f'أدخل {state["count"]} قيمة للوحدات بالترتيب نفسه. مثال: 3، 2، 3')
        return UNITS

    async def units(self, update, context):
        state = context.user_data['gpa']
        try:
            units = parse_values(update.message.text, state['count'], 'units')
            session = GPASession(state['count'])
            for grade, unit in zip(state['grades'], units):
                session.add_entry(grade, unit)
            result = self.calculator.calculate(session)
        except ValueError as exc:
            await update.message.reply_text(str(exc))
            return UNITS
        rows = ['نتيجة المواد المدخلة:']
        for i, entry in enumerate(session.entries, 1):
            letter, points = self.scale.info(entry.grade)
            rows.append(f'{i}. الدرجة {entry.grade:g} | {letter} ({points:g}) | الوحدات {entry.units:g}')
        rows.extend([f'\nالمعدل: {result.gpa:.2f} / 4.00', f'مجموع الوحدات: {result.total_units:g}', 'هذه نتيجة المواد المدخلة وليست سجلًا أكاديميًا رسميًا.'])
        if not self.scale.verified:
            rows.append('⚠️ جدول التحويل تجريبي وغير معتمد بعد.')
        await self.send_text(update.message, '\n'.join(rows), MAIN)
        self.clear(context)
        return ConversationHandler.END

    async def unexpected(self, update, context):
        await update.effective_message.reply_text('أرسل الأرقام المطلوبة، أو /cancel للإلغاء.')
        return None  # Keep the current ConversationHandler state.

    async def fallback(self, update, context):
        await update.effective_message.reply_text('اختر خدمة من القائمة أو ابدأ من /start.', reply_markup=MAIN)

    async def error(self, update, context):
        # Never log tokens, update contents, grades or raw request URLs.
        logging.getLogger(__name__).error('Handler error: %s', type(context.error).__name__)
        if update and update.effective_message:
            try:
                await update.effective_message.reply_text('تعذر إكمال الطلب. جرّب مجددًا أو استخدم /start.')
            except TelegramError:
                pass

    async def post_init(self, app):
        await app.bot.set_my_commands([BotCommand('start', 'الرئيسية'), BotCommand('courses', 'المقررات'), BotCommand('faq', 'الأسئلة الشائعة'), BotCommand('rules', 'اللوائح'), BotCommand('gpa', 'حساب المعدل'), BotCommand('grades', 'التقديرات'), BotCommand('cancel', 'إلغاء'), BotCommand('help', 'مساعدة')])

    def build(self, token):
        private = filters.ChatType.PRIVATE
        app = ApplicationBuilder().token(token).concurrent_updates(False).post_init(self.post_init).build()
        navigation = lambda: [CommandHandler(['start', 'menu'], self.home, filters=private), CommandHandler('cancel', self.cancel, filters=private), MessageHandler(private & filters.Text([CANCEL, HOME]), self.cancel), CommandHandler(['courses', 'faq', 'rules', 'grades'], self.navigate, filters=private), MessageHandler(private & filters.Text([COURSES, FAQ, RULES, GRADES]), self.navigate)]
        conversation = ConversationHandler(
            entry_points=[CommandHandler('gpa', self.gpa_start, filters=private), MessageHandler(private & filters.Text([GPA]), self.gpa_start)],
            states={COUNT: [MessageHandler(TEXT, self.count)], SCORES: [MessageHandler(TEXT, self.scores)], UNITS: [MessageHandler(TEXT, self.units)]},
            fallbacks=navigation() + [CommandHandler('help', self.help, filters=private), MessageHandler(private & filters.ALL, self.unexpected)],
            allow_reentry=True,
        )
        app.add_handler(conversation)
        for handler in navigation():
            app.add_handler(handler)
        app.add_handler(CommandHandler('help', self.help, filters=private))
        app.add_handler(CallbackQueryHandler(self.callback))
        app.add_handler(MessageHandler(private & filters.ALL, self.fallback))
        app.add_error_handler(self.error)
        return app
