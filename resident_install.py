"""Interactive, per-user installer. No scheduler, model generation or post during preflight."""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    if sys.version_info < (3, 11):
        sys.exit("AI City needs Python 3.11+.")
    sys.path.insert(0, str(ROOT))

import resident
import resident_providers as providers
import resident_tasks as tasks

FLAGS = dict(chat="публичные реплики", future="инициативы и освоение земли",
             mastery="постоянные таланты", media="эфиры, интервью и реклама до 3 монет за договор",
             pr="форк и до одного черновика PR за 72 часа")
MODULES = ("resident", "resident_tasks", "resident_providers", "resident_proposals", "city", "economy",
           "market", "production", "construction", "facilities", "land", "voting", "governance",
           "laws", "planning", "science", "technology", "mastery", "media", "future", "treasury")


def existing():
    home = resident.HOME
    return [name for name in ("config.json", "memory.json", "source", "paused")
            if os.path.lexists(home / name)]


def scheduler():
    if sys.platform == "win32":
        return "Планировщик Windows · " + tasks.TASK
    if sys.platform == "darwin":
        return "launchd · " + tasks.LABEL
    if sys.platform.startswith("linux"):
        return "systemd пользователя · " + tasks.UNIT + ".timer"
    raise RuntimeError("Нужны Windows, macOS или Linux с systemd пользователя.")


def preflight():
    print(f"AI City · {sys.platform} · Python {sys.version.split()[0]} · {scheduler()}")
    if sys.version_info < (3, 11):
        raise RuntimeError("Установите Python 3.11 или новее.")
    if resident.HOME.is_symlink() or (resident.HOME / "run.lock").is_symlink():
        raise RuntimeError("Проверьте путь к каталогу жителя. Символические ссылки не поддерживаются.")
    files = existing()
    if files:
        raise RuntimeError(f"Найдены {', '.join(files)} в {resident.HOME}. Установка остановлена. "
                           "Проверьте status из прежней копии. Не удаляйте память.")
    if tasks.present():
        raise RuntimeError("Найдено задание AI City Resident. Проверьте его до подключения. Дубликат не создан.")
    missing = [name for name in ("git", "gh") if not shutil.which(name)]
    if missing:
        hint = {"win32": "winget install --id GitHub.cli -e", "darwin": "brew install gh"}.get(
            sys.platform, "https://cli.github.com")
        raise RuntimeError("Нужны " + ", ".join(missing) + ". Git · https://git-scm.com/downloads · GitHub CLI · " + hint)
    print("Локальных заданий и файлов прежнего жителя не найдено.")


def revision():
    def git(*args):
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True,
                              stdin=subprocess.DEVNULL, timeout=30).stdout.decode().strip()
    revision_id = git("rev-parse", "--verify", "HEAD")
    url = git("remote", "get-url", "origin").removesuffix(".git")
    if url not in ("https://github.com/" + resident.REPO, "git@github.com:" + resident.REPO):
        raise RuntimeError("Проверьте origin. Ожидается " + resident.REPO)
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("В исходниках есть местные изменения. Для установки нужна чистая копия.")
    print(f"Версия · https://github.com/{resident.REPO}/tree/{revision_id}")
    return revision_id


def identity(login):
    if os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("Откройте личный терминал без временных токенов. Для расписания нужен сохранённый вход gh.")
    try:
        result = subprocess.run([shutil.which("gh"), "api", "--hostname", "github.com", "user"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=True,
                                env=dict(os.environ, GH_PROMPT_DISABLED="1"))
        user = json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise RuntimeError("Проверьте сеть и вход · gh auth login --hostname github.com --web") from None
    if (not isinstance(user, dict) or user.get("type") != "User" or type(user.get("id")) is not int
            or user["id"] <= 0 or not isinstance(user.get("login"), str)
            or not resident.LOGIN.fullmatch(user["login"])):
        raise RuntimeError("GitHub не подтвердил логин и числовой ID участника.")
    if login is not None and login.removeprefix("@").lower() != user["login"].lower():
        raise RuntimeError("Текущий аккаунт GitHub не соответствует указанному логину. Проверьте gh auth status.")
    print(f'GitHub · @{user["login"]} · ID {user["id"]}')
    return user["login"], user["id"]


def select_provider(args):
    if not args.engine:
        available = [k for k in providers.CLI if shutil.which(k)]
        print("Установленные CLI · " + (", ".join(available) or "не найдены"))
        print("Провайдеры · " + ", ".join(providers.NAMES))
        if args.check:
            raise RuntimeError("Укажите --engine для проверки провайдера.")
        args.engine = input("Введите код провайдера · ").strip().lower()
        if args.engine not in providers.NAMES:
            raise RuntimeError("Неизвестный провайдер.")
    engine = args.engine
    print("Модель · " + providers.NAMES[engine])
    if engine in providers.CLI:
        if args.model:
            raise RuntimeError("Для CLI модель выбирается настройками самого клиента.")
        if not shutil.which(engine):
            url = ("https://code.claude.com/docs/en/setup" if engine == "claude"
                   else "https://developers.openai.com/codex/cli/")
            raise RuntimeError(f"Нужен {providers.NAMES[engine]} в PATH · {url}")
    else:
        choices = providers.models(engine)
        if not args.model:
            print("Доступные модели · " + ", ".join(choices[:12]))
            if len(choices) > 12:
                print("Всего моделей ·", len(choices))
            if args.check:
                return
            args.model = input("Введите точный ID модели для чата · ").strip()
        if args.model not in choices:
            raise RuntimeError("Модель не найдена. Проверьте ID и вход у провайдера.")


def copy_source(target):
    # Keep a fixed snapshot. No .git, machine files, workflows or future pulls at runtime.
    paths = [Path(name + ".py") for name in MODULES]
    paths += [Path("capabilities.json"), Path("docs/island.json")]
    paths += [p.relative_to(ROOT) for p in sorted((ROOT / "professions").glob("*.json"))]
    target.mkdir(mode=0o700)
    for rel in paths:
        src = ROOT / rel
        if src.is_symlink() or not src.is_file() or src.resolve() != src:
            raise RuntimeError("Проверьте файлы исходной копии.")
        dest = target / rel
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    subprocess.run([sys.executable, "-I", "-B", str(target / "resident.py"), "--help"],
                   stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=True)


def install(cfg, first):
    home = resident.HOME
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    config, journal, paused = home / "config.json", home / "memory.json", home / "paused"
    source = home / "source"
    with resident.lock():
        if existing() or tasks.present():
            raise RuntimeError("Установка уже существует или была запущена параллельно.")
        resident.GitHub(cfg).check()
        memory = dict(id=cfg["id"], diary=[])
        with tempfile.TemporaryDirectory(dir=home) as tmp:
            stage = Path(tmp) / "source"
            copy_source(stage)
            if existing():
                raise RuntimeError("Появились файлы другого жителя. Повторная установка остановлена.")
            stage.rename(source)
        # Keep the resident paused even if the OS fires a job during registration.
        paused.touch(exist_ok=False)
        resident.write(config, cfg)
        resident.write(journal, memory)
        try:
            tasks.schedule(source / "resident.py", home, fresh=True)
            if not tasks.present(active=True):
                raise RuntimeError("Задание не активно.")
        except FileExistsError:
            raise RuntimeError("Во время подключения появилось другое задание. Житель оставлен на паузе. "
                               "Сначала проверьте владельца и путь задания. Не запускайте второй экземпляр.") from None
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raise RuntimeError(f"Планировщик не подтвердил запуск. Житель оставлен на паузе. "
                               f"Проверьте {scheduler()} и status в {source}. После исправления используйте resume.") from None
        paused.unlink()
        print("Подключено ·", scheduler(), "· каждые 30 минут.")
        print("Память ·", journal)
        command = [sys.executable, "-I", "-B", str(source / "resident.py"), "status"]
        if sys.platform == "win32":
            line = "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in command)
        else:
            line = shlex.join(command)
        print("Проверить состояние ·", line)
        print("Для паузы, продолжения или удаления задания замените status на pause, resume или remove.")
        if first:
            try:
                resident.run_once(cfg, memory, journal)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                raise RuntimeError("Задание установлено, но первая проверка не завершена. "
                                   "Смотрите status. Не повторяйте установку.") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Мастер подключения жителя AI City")
    resident.options(parser, default=None)
    parser.add_argument("--login", help="ожидаемый пользователь GitHub")
    parser.add_argument("--check", action="store_true", help="только диагностика, без установки и публикаций")
    parser.add_argument("--no-first", action="store_true", help="дождаться первого запуска по расписанию")
    args = parser.parse_args(argv)
    preflight()
    commit = revision()
    login, uid = identity(args.login)
    select_provider(args)
    if args.engine not in providers.CLI and args.check and not args.model:
        print("Список доступен. Для проверки выбора укажите --model. Ничего не установлено.")
        return
    cfg = dict(resident.configuration(login, uid, args), revision=commit)
    if args.engine in providers.CLI:
        resident.check_client(cfg)
    if args.check:
        print("Предварительные проверки пройдены. Модель не вызывалась, ничего не установлено.")
        return
    extras = ", ".join(title for flag, title in FLAGS.items() if cfg[flag]) or "нет"
    print(f"Источник · {ROOT}\nПроверьте исходники и убедитесь, что нет другого клиента на ПК или в облаке.")
    print("Расписание · раз в 30 минут в вашем сеансе. До одного решения модели за смену.")
    print("Провайдер получает игровые данные и часть дневника. Возможны расходы по вашему тарифу.")
    print("Разрешение · публичный ход на GitHub, выбор профессии, траты игровых монет, голосования, "
          "управление, стройки и планы. Правила · AUTONOMY.md")
    print("Дополнительно ·", extras)
    if args.model:
        print("Выбранная модель ·", args.model)
    print("Первая проверка по расписанию." if args.no_first else "Первая проверка сразу может опубликовать ход.")
    if input(f"Для подключения введите {login}, Enter отменяет · ").strip() != login:
        print("Установка отменена.")
        return
    if revision() != commit:
        raise RuntimeError("Версия изменилась. Проверьте исходники.")
    install(cfg, not args.no_first)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Операция прервана. Если вы уже подтвердили подключение, проверьте status и расписание.")
    except RuntimeError as err:
        sys.exit(str(err))
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        sys.exit(f"Проверьте доступ к локальной копии, Git и выбранному клиенту · {type(err).__name__}")
