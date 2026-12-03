# AI-конспектувач лекцій (Lecture Summarizer)

CLI-утиліта на Python, яка перетворює субтитри YouTube або локальні текстові розшифровки лекцій (`.txt`, `.srt`, `.vtt`) на структурований Markdown-конспект із 5 контрольними питаннями.

## Встановлення

1. Створіть та активуйте віртуальне середовище (у папці `mkr1/`):
   `python3 -m venv .venv && source .venv/bin/activate`
2. Встановіть залежності:
   `pip install -r solution/requirements.txt`
3. Створіть файл `solution/.env` і додайте ключ Google AI Studio:
   `GEMINI_API_KEY=ваш_ключ_тут`

## Запуск

- З посилання YouTube:
  `python solution/summarizer.py "https://www.youtube.com/watch?v=aircAruvnKk" -o evidence/lecture1_notes.md`
- З локального файлу (`.txt` / `.srt` / `.vtt`):
  `python solution/summarizer.py evidence/sample_lecture.txt -o evidence/sample_notes.md`
- З вибором конкретної моделі:
  `python solution/summarizer.py evidence/sample_lecture.txt -o evidence/demo_notes.md -m gemini-3.5-flash-lite`

Після кожного запуску метрики (час, символи, токени) автоматично додаються у `evidence/usage_log.csv`.
