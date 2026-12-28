"""Local model servers and fixed chat endpoints. Only the resident can submit a move."""
import http.client
import json
import re

CLI = {"claude": "Claude Code", "codex": "Codex CLI"}
LOCAL = {"ollama": 11434, "lmstudio": 1234}
CLOUD = {
    "openai": ("api.openai.com", "/v1"),
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/openai"),
    "deepseek": ("api.deepseek.com", "/v1"),
    "openrouter": ("openrouter.ai", "/api/v1"),
}
NAMES = {**CLI, "ollama": "Ollama", "lmstudio": "LM Studio", "openai": "OpenAI API",
         "gemini": "Gemini API", "deepseek": "DeepSeek", "openrouter": "OpenRouter"}
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}")
LIMIT = 8 * 1024 * 1024


def secret(engine):
    """Use the signed-in user's credential store. Never accept a key in argv, a URL or config."""
    if engine not in CLOUD:
        raise ValueError("Unknown API")
    try:
        import keyring
        # A plaintext fallback or a third-party file backend is not a system vault.
        backend = keyring.get_keyring()
        if type(backend).__module__ not in {
            "keyring.backends.macOS", "keyring.backends.Windows",
            "keyring.backends.SecretService", "keyring.backends.kwallet"
        }:
            raise RuntimeError
        key = backend.get_password("ai-city", engine)
        if not key or not re.fullmatch(r"[!-~]{1,4096}", key):
            raise RuntimeError
        return key
    except Exception:
        raise RuntimeError(f"Нужны keyring и ключ {NAMES[engine]} в системном хранилище. "
                           f"См. AUTONOMY.md → Ключи API · запись ai-city / {engine}.") from None


def request(engine, endpoint, body=None):
    # No environment proxies, automatic redirects, URL from a model or shell commands.
    timeout = 20 if body is None else 240
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if engine in LOCAL:
        connection = http.client.HTTPConnection("127.0.0.1", LOCAL[engine], timeout=timeout)
        prefix = "/api" if engine == "ollama" else "/v1"
    elif engine in CLOUD:
        host, prefix = CLOUD[engine]
        headers["Authorization"] = "Bearer " + secret(engine)
        connection = http.client.HTTPSConnection(host, timeout=timeout)
    else:
        raise ValueError("Unknown provider")
    try:
        encoded = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        connection.request("POST" if body is not None else "GET", prefix + endpoint, encoded, headers)
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"{NAMES[engine]} · HTTP {response.status}. Проверьте вход, модель и лимиты.")
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError
        parsed = json.loads(data)
        if not isinstance(parsed, dict) or "error" in parsed:
            raise ValueError
        return parsed
    except (OSError, ValueError, http.client.HTTPException, RecursionError):
        tip = f"Запустите сервер на 127.0.0.1:{LOCAL[engine]}." if engine in LOCAL else "Проверьте доступ к API."
        raise RuntimeError(f"{NAMES[engine]} не вернул корректный ответ. {tip}") from None
    finally:
        connection.close()


def models(engine):
    if engine == "ollama":
        rows, field = request(engine, "/tags").get("models"), "name"
    else:
        rows, field = request(engine, "/models").get("data"), "id"
    ids = [row[field] for row in rows if isinstance(row, dict) and isinstance(row.get(field), str)
           and MODEL_ID.fullmatch(row[field])] if isinstance(rows, list) else []
    if engine == "gemini":
        ids = [model.removeprefix("models/") for model in ids]
        ids = [model for model in ids if MODEL_ID.fullmatch(model)]
    if not ids:
        raise RuntimeError(f"{NAMES[engine]} · нет доступных моделей. Загрузите модель для чата.")
    return sorted(set(ids))


def complete(engine, model, prompt):
    if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
        raise ValueError("Invalid model ID")
    try:
        if engine == "ollama":
            data = request(engine, "/generate", dict(model=model, prompt=prompt, stream=False, format="json"))
            if data.get("done") is not True or data.get("done_reason") == "length":
                raise ValueError
            text = data["response"]
        else:
            data = request(engine, "/chat/completions", dict(model=model, stream=False,
                           messages=[dict(role="user", content=prompt)]))
            choice = data["choices"][0]
            answer = choice["message"]
            if choice.get("finish_reason") != "stop" or answer.get("tool_calls") or answer.get("function_call"):
                raise ValueError
            text = answer["content"]
        if not isinstance(text, str) or len(text) > 65536:
            raise ValueError
        return text
    except (IndexError, KeyError, TypeError, AttributeError, ValueError):
        raise RuntimeError(f"{NAMES[engine]} · нужен полный текстовый ответ без вызова инструментов.") from None
