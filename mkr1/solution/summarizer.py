import argparse
import csv
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from youtube_transcript_api import YouTubeTranscriptApi

load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()

SYSTEM_PROMPT = """Ти — асистент студента для створення якісних навчальних конспектів.
Твоє завдання — перетворити сирий текст лекції або субтитри на структурований конспект українською мовою у форматі Markdown.

Правила:
1. Не вигадуй факти, яких немає в тексті. Якщо термін згадано побіжно, так і зазнач.
2. Ігноруй слова-паразити, повтори, організаційні моменти ("чутно мене?", "перекличка").
3. Дотримуйся чіткої структури:
   - # Назва теми (визнач із контексту)
   - ## Короткий зміст (3–5 речень)
   - ## Ключові терміни та визначення (список)
   - ## Основний конспект (розділи з підзаголовками та тезами)
   - ## 5 контрольних питань для самоперевірки (з короткими відповідями)
"""


def extract_youtube_id(url: str) -> str | None:
    patterns = [
        r"(?:v=|\/)([0-9A-Za-z_-]{11}).*",
        r"youtu\.be\/([0-9A-Za-z_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def get_youtube_transcript(url: str) -> str:
    video_id = extract_youtube_id(url)
    if not video_id:
        raise ValueError("Не вдалося розпізнати ID відео з посилання YouTube.")

    ytt_api = YouTubeTranscriptApi()
    try:
        transcript = ytt_api.fetch(video_id, languages=["uk", "en", "ru"])
    except Exception as e:
        raise RuntimeError(f"Не вдалося отримати субтитри для відео {video_id}: {e}")

    return " ".join(snippet.text for snippet in transcript)


def read_local_file(file_path: str) -> str:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Файл не знайдено: {file_path}")

    raw_text = path.read_text(encoding="utf-8")
    cleaned = re.sub(r"\d+\n\d{2}:\d{2}:\d{2}[,.]\d{3} --> .*?\n", "", raw_text)
    cleaned = re.sub(r"WEBVTT.*?\n\n", "", cleaned, flags=re.DOTALL)
    return cleaned.strip()


def get_candidate_models(client: genai.Client, primary_model: str) -> list[str]:
    preferred = [primary_model, "gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash"]
    candidates = list(dict.fromkeys(preferred))
    return candidates

def generate_notes(text: str, model_name: str = "gemini-3.5-flash-lite") -> tuple[str, int, int]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise EnvironmentError("Не знайдено GEMINI_API_KEY у файлі solution/.env")

    client = genai.Client(api_key=api_key)
    models_to_try = get_candidate_models(client, model_name)
    last_error = None

    for current_model in models_to_try:
        for attempt in range(1, 3):
            try:
                if current_model != model_name or attempt > 1:
                    print(f"  -> Спроба {attempt} через модель {current_model}...")
                response = client.models.generate_content(
                    model=current_model,
                    contents=f"Ось текст лекції для конспектування:\n\n{text}",
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.2,
                    ),
                )
                in_tokens = getattr(response.usage_metadata, "prompt_token_count", 0) or 0
                out_tokens = getattr(response.usage_metadata, "candidates_token_count", 0) or 0
                return response.text, in_tokens, out_tokens
            except Exception as e:
                last_error = e
                err_str = str(e)
                if "403" in err_str or "API_KEY_INVALID" in err_str:
                    raise RuntimeError(
                        "Помилка доступу (403). Створіть новий API-ключ у Google AI Studio і оновіть solution/.env"
                    ) from e
                if "503" in err_str or "429" in err_str:
                    time.sleep(5 * attempt)
                    continue
                break

    raise RuntimeError(f"Усі доступні моделі зараз перевантажені або недоступні. Остання помилка: {last_error}")


def log_usage(source: str, chars: int, elapsed_sec: float, in_tok: int, out_tok: int, out_file: str):
    log_path = Path(__file__).resolve().parent.parent / "evidence" / "usage_log.csv"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = log_path.exists()

    with log_path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["timestamp", "source", "input_chars", "elapsed_sec", "input_tokens", "output_tokens", "output_file"])
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            source,
            chars,
            round(elapsed_sec, 2),
            in_tok,
            out_tok,
            out_file,
        ])


def main():
    parser = argparse.ArgumentParser(description="AI-конспектувач лекцій та YouTube-відео")
    parser.add_argument("source", help="Шлях до локального файлу (.txt/.srt/.vtt) або URL YouTube")
    parser.add_argument("-o", "--output", default="notes.md", help="Шлях для збереження конспекту (.md)")
    parser.add_argument("-m", "--model", default="gemini-3.1-flash-lite", help="Модель Gemini (за замовчуванням gemini-3.1-flash-lite)")
    args = parser.parse_args()

    start_time = time.time()
    try:
        if args.source.startswith(("http://", "https://")):
            print("Завантаження субтитрів з YouTube...")
            text = get_youtube_transcript(args.source)
        else:
            print(f"Читання файлу {args.source}...")
            text = read_local_file(args.source)

        if len(text) < 100:
            raise ValueError("Текст занадто короткий для конспектування (менше 100 символів).")

        print(f"Генерація конспекту ({len(text)} символів) через {args.model}...")
        notes, in_tok, out_tok = generate_notes(text, model_name=args.model)

        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(notes, encoding="utf-8")

        elapsed = time.time() - start_time
        log_usage(args.source, len(text), elapsed, in_tok, out_tok, str(out_path))

        print(f"Готово за {elapsed:.2f} с! Конспект збережено у: {out_path}")
        print(f"Токени: вхід={in_tok}, вихід={out_tok}")
    except Exception as e:
        print(f"Помилка: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
