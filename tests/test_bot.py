import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from academy.domain import GradeScale, GPASession, GPACalculator, parse_values, parse_count
from academy.content import ContentRepository, CourseService, FAQService, ServiceRouter
from academy.bot import AcademyBot, COUNT, SCORES, UNITS
from telegram.ext import ConversationHandler
from telegram.error import TimedOut

ROOT = Path(__file__).resolve().parents[1]


def scale():
    return GradeScale(json.loads((ROOT/'data/grade_scale.json').read_text(encoding='utf-8')))


def bot():
    return AcademyBot(ContentRepository(ROOT/'data/content.json'), scale(), ROOT/'materials')


class DomainTests(unittest.TestCase):
    def test_weighted_gpa(self):
        session = GPASession(3)
        for g, u in [(80, 3), (75, 2), (90, 3)]:
            session.add_entry(g, u)
        result = GPACalculator(scale()).calculate(session)
        self.assertAlmostEqual(result.gpa, 3.5625)
        self.assertEqual(result.total_units, 8)

    def test_boundaries(self):
        self.assertEqual(scale().info(90), ('A', 4))
        self.assertEqual(scale().info(89.99), ('A-', 3.7))
        self.assertEqual(scale().info(0), ('F', 0))
        self.assertEqual(scale().info(100), ('A', 4))

    def test_invalid_numbers(self):
        for value in ['nan', 'inf', '-inf', '101', '-1', 'hello']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_values(value, 1, 'grades')
        for value in ['0', '-1', '101', 'nan']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_values(value, 1, 'units')

    def test_arabic(self):
        self.assertEqual(parse_values('٨٠٫٥، ٧٥،٩٠', 3, 'grades'), [80.5, 75, 90])
        self.assertEqual(parse_count('٣'), 3)

    def test_count_and_empty(self):
        for value in ['80,,90', '80,90', '80,75,90,']:
            with self.assertRaises(ValueError):
                parse_values(value, 3, 'grades')
        for value in ['0', '2.5', '101', '-3']:
            with self.assertRaises(ValueError):
                parse_count(value)

    def test_composition(self):
        a, b = GPASession(1), GPASession(1)
        a.add_entry(90, 3)
        self.assertEqual(len(b.entries), 0)
        with self.assertRaises(ValueError):
            a.add_entry(70, 3)
        with self.assertRaises(ValueError):
            GPACalculator(scale()).calculate(b)

    def test_repository_and_polymorphism(self):
        repo = ContentRepository(ROOT/'data/content.json')
        router = ServiceRouter({'courses': CourseService(repo), 'faq': FAQService(repo)})
        self.assertTrue(router.menu_for('courses')[0].action.startswith('course:'))
        self.assertTrue(router.menu_for('faq')[0].action.startswith('faq:'))

    def test_path_escape(self):
        repo = ContentRepository(ROOT/'data/content.json')
        from academy.domain import LectureFile
        with self.assertRaises(ValueError):
            repo.local_file(LectureFile('x', 'intro', 'x', '../secret.pdf'), ROOT/'materials')

    def test_application_build_offline(self):
        # Ignore host proxy settings for this offline construction test.
        with patch.dict(os.environ, {k: '' for k in ('ALL_PROXY', 'HTTP_PROXY', 'HTTPS_PROXY', 'all_proxy', 'http_proxy', 'https_proxy')}):
            application = bot().build('123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk')
        self.assertEqual(application.concurrent_updates, 1)
        self.assertGreater(len(application.handlers[0]), 5)


class FlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.bot = bot()
        self.status = SimpleNamespace(delete=AsyncMock())
        self.message = SimpleNamespace(text='', reply_text=AsyncMock(return_value=self.status), reply_document=AsyncMock())
        self.update = SimpleNamespace(message=self.message, effective_message=self.message, effective_chat=SimpleNamespace(type='private'))
        self.context = SimpleNamespace(user_data={})

    async def test_complete_flow_and_cleanup(self):
        self.assertEqual(await self.bot.gpa_start(self.update, self.context), COUNT)
        self.message.text = '3'
        self.assertEqual(await self.bot.count(self.update, self.context), SCORES)
        self.message.text = '80،75،90'
        self.assertEqual(await self.bot.scores(self.update, self.context), UNITS)
        self.message.text = '3،0،3'
        self.assertEqual(await self.bot.units(self.update, self.context), UNITS)
        self.message.text = '3،2،3'
        self.assertEqual(await self.bot.units(self.update, self.context), ConversationHandler.END)
        self.assertNotIn('gpa', self.context.user_data)
        self.assertIn('3.56', self.message.reply_text.call_args.args[0])

    async def test_cancel_isolation(self):
        other = SimpleNamespace(user_data={'gpa': {'count': 2}})
        await self.bot.gpa_start(self.update, self.context)
        await self.bot.cancel(self.update, self.context)
        self.assertNotIn('gpa', self.context.user_data)
        self.assertEqual(other.user_data['gpa']['count'], 2)

    async def test_all_content_routes(self):
        for route in ['home','courses','faqs','rules','grades','course:oop','group:oop_a','group:oop_b','lecture:intro','faq:contact','category:pass','rule:pass:pass','file:intro_pdf']:
            await self.bot.show(self.message, route)
        self.message.reply_document.assert_awaited_once()

    async def test_single_regulation_opens_directly_and_goes_back_to_rules(self):
        await self.bot.show(self.message, 'category:warn')
        call = self.message.reply_text.call_args
        self.assertIn('يجيك إنذار', call.args[0])
        self.assertEqual(call.kwargs['reply_markup'].inline_keyboard[-1][0].callback_data, 'rules')

    async def test_local_document_send(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            self.bot.materials = Path(directory)
            filename = self.bot.repo.files['intro_pdf'].path
            (Path(directory)/filename).write_bytes(b'%PDF-1.4\n')
            await self.bot.show(self.message, 'file:intro_pdf')
            self.message.reply_document.assert_awaited_once()
            self.assertEqual(self.message.reply_document.call_args.kwargs['write_timeout'], 120)
            self.assertIn('جارٍ إرسال الملف', self.message.reply_text.call_args.args[0])
            self.status.delete.assert_awaited_once()

    async def test_document_timeout_does_not_claim_failure(self):
        self.message.reply_document.side_effect = TimedOut()
        await self.bot.show(self.message, 'file:intro_pdf')
        self.assertIn('قد يكون الملف وصلك', self.message.reply_text.call_args.args[0])
        self.assertNotIn('تعذر إرسال الملف', self.message.reply_text.call_args.args[0])

    async def test_missing_document_reports_failure(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            self.bot.materials = Path(directory)
            await self.bot.show(self.message, 'file:intro_pdf')
        self.assertIn('تعذر إرسال الملف', self.message.reply_text.call_args.args[0])

    async def test_stale_callback(self):
        query = SimpleNamespace(answer=AsyncMock(), message=self.message, data='course:missing')
        self.update.callback_query = query
        await self.bot.callback(self.update, self.context)
        self.assertIn('لم يعد متاح', self.message.reply_text.call_args.args[0])

    async def test_active_session_blocks_old_buttons(self):
        await self.bot.gpa_start(self.update, self.context)
        self.update.callback_query = SimpleNamespace(answer=AsyncMock(), message=self.message, data='courses')
        await self.bot.callback(self.update, self.context)
        self.assertIn('أكمل الحساب', self.message.reply_text.call_args.args[0])
        self.assertIn('gpa', self.context.user_data)

    async def test_long_message_chunks(self):
        await self.bot.send_text(self.message, '🎓'*4000)
        self.assertGreater(self.message.reply_text.await_count, 1)
        for call in self.message.reply_text.call_args_list:
            self.assertLessEqual(len(call.args[0].encode('utf-16-le'))//2, 3500)


if __name__ == '__main__':
    unittest.main()
