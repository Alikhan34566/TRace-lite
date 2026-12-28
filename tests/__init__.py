"""Тесты никогда не ходят к настоящим LLM: пустой ключ в окружении важнее ключа из .env."""
import os

os.environ["GEMINI_API_KEY"] = os.environ["GROQ_API_KEY"] = ""
