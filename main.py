"""Run from any working directory: python /path/to/main.py"""
import json
import logging
import os
from pathlib import Path
from dotenv import load_dotenv
from academy.content import ContentRepository
from academy.domain import GradeScale
from academy.bot import AcademyBot

ROOT = Path(__file__).resolve().parent


def main():
    load_dotenv(ROOT / '.env')
    token = os.getenv('BOT_TOKEN', '').strip()
    if not token or token == 'PUT_NEW_TOKEN_HERE':
        raise SystemExit('انسخ .env.example إلى .env وضع التوكن الجديد في BOT_TOKEN.')
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s: %(message)s')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    repository = ContentRepository(ROOT / 'data' / 'content.json')
    scale = GradeScale(json.loads((ROOT / 'data' / 'grade_scale.json').read_text(encoding='utf-8')))
    app = AcademyBot(repository, scale, ROOT / 'materials').build(token)
    print('البوت يعمل. لإيقافه اضغط Ctrl+C.')
    app.run_polling(allowed_updates=['message', 'callback_query'])


if __name__ == '__main__':
    main()
