# pkp-ojs-django — Open Journal Systems, переписанный на Django

**Это [Open Journal Systems (OJS) 3.5](https://pkp.sfu.ca/software/ojs/) от Public Knowledge Project,
переделанный с PHP на Python/Django.**

OJS — самая распространённая открытая платформа для научных журналов: приём статей,
рецензирование, редакционный процесс, выпуски и публикация на сайте журнала. Этот проект
повторяет OJS по логике и внешнему виду, но построен на Django. Его сделали ради удобства:
на Python и Django журнал проще запускать, дорабатывать под себя и сопровождать.

> Проект не связан с Public Knowledge Project и не является официальной версией OJS.

## Статус: проект развивается

Уже перенесено:

- публичный сайт журнала (тема OJS по умолчанию: главная, выпуски, статьи, страницы «О журнале»);
- подача статьи (мастер подачи OJS 3.5);
- редакционная панель: подачи с представлениями и счётчиками, страница статьи (workflow),
  решения редактора, рецензенты, обсуждения, публикация;
- страница статьи для автора и кабинет рецензента;
- управление выпусками;
- импорт журнала из существующей установки OJS (дамп базы + файлы).

Проект будет развиваться дальше. Чем больше у репозитория звёзд ⭐, тем больше времени мы сможем
в него вкладывать: звёзды показывают, что проект нужен, и помогают решать, что улучшать в первую очередь.

## Как помочь

Вы можете вносить свои доработки, чтобы проект становился лучше:

1. Сделайте fork репозитория и создайте ветку для своей доработки.
2. Внесите изменения и проверьте, что проходят тесты: `.venv/bin/python manage.py test`.
3. Откройте Pull Request с описанием, что и зачем вы изменили.

Нашли ошибку или есть идея — откройте Issue. Особенно полезно: перенос оставшихся частей OJS
(настройки журнала, статистика, плагины, DOI), переводы и тесты.

## In English

**pkp-ojs-django** is [Open Journal Systems (OJS) 3.5](https://pkp.sfu.ca/software/ojs/) by the
Public Knowledge Project rewritten from PHP to Python/Django — a platform for scholarly journals
(submissions, peer review, editorial workflow, issues and publishing). It follows OJS logic and
markup, and was built for convenience: a Django codebase is easier to run, extend and maintain.
Not affiliated with PKP.

The project is actively developed and will keep improving — the more stars ⭐ it gets, the more
effort goes into it. Contributions are welcome: fork, make your change, run the tests and open a
Pull Request, or open an Issue with bugs and ideas.

## Как устроен порт

Оригинальные исходники OJS для сверки: https://github.com/pkp/ojs (ветка `stable-3_5_0`).

**Публичная часть не менялась.** Шаблоны Smarty темы по умолчанию перенесены в Django-шаблоны
с той же разметкой и CSS-классами. CSS собран из оригинальных LESS-файлов темы, а строки
интерфейса берутся из оригинальных `.po`-файлов OJS (en, ru). Поэтому сайт выглядит и называет
всё так же, как OJS.

## Запуск

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo          # демо-журнал /demo/ с пользователями, выпусками и статьями
.venv/bin/python manage.py runserver
```

Откройте http://localhost:8000/ (журнал: `/demo/`, админка Django: `/admin/`).
Демо-пользователи: `admin`, `editor`, `seceditor`, `reviewer1`, `reviewer2`, `author`.
Пароль задан в `DEMO_PASSWORD` в `core/management/commands/seed_demo.py` (только для разработки).
Письма выводятся в консоль сервера (`EMAIL_BACKEND = console`).

Тесты (полный цикл: регистрация → подача → рецензия → решения → публикация):

```bash
.venv/bin/python manage.py test workflow
```

## Импорт журнала из OJS

Импорт берёт обычный `mysqldump` базы OJS 3.x; MySQL для этого не нужен:

```bash
.venv/bin/python manage.py import_ojs dump.sql.gz \
    --files-dir  /путь/к/files_dir \
    --public-dir /путь/к/public_files_dir \
    [--journal path] [--replace]
```

Что переносится:
- настройки журнала, тема (цвет, описание на главной), логотип и картинка главной;
- пользователи; пароли OJS (bcrypt) продолжают работать, при первом входе они перехешируются в формат Django;
- группы и роли, разделы, жанры;
- выпуски: порядок, текущий выпуск, обложки, гранки выпуска, DOI;
- статьи: версии публикаций, ключевые слова, дисциплины, авторы с аффилиациями и ORCID, гранки;
- файлы: копируются только те, что лежат в `--files-dir`; остальные записываются ссылкой `ojs_missing/<путь>`;
- рецензирование: раунды, рецензенты, комментарии рецензентов, решения, участники, обсуждения, объявления.

Если логин уже занят пользователем с другим email, к нему добавляется суффикс `_<путь журнала>`.
Код импорта: `core/ojs_import/`.

## Соответствие OJS → Django

| OJS (PHP) | Django |
|---|---|
| `journals`, `journal_settings` (context) | `journals.Journal` (многоязычные поля в JSON `{locale: value}`) |
| `sections`, `categories`, `genres`, `announcements` | `journals.Section/Category/Genre/Announcement` |
| `users`, `user_groups`, `user_user_groups`, `Role::ROLE_ID_*` | `accounts.User/UserGroup/UserUserGroup` (те же ID ролей) |
| `submissions`, `publications`, `authors` | `submissions.Submission/Publication/Author` |
| `submission_files` (`SUBMISSION_FILE_*` stages), `genres` | `submissions.SubmissionFile` (те же константы) |
| `publication_galleys` | `submissions.Galley` |
| `issues`, `issue_galleys` | `issues.Issue/IssueGalley` (`getIssueIdentification` портирован) |
| `stage_assignments` | `workflow.StageAssignment` |
| `review_rounds`, `review_assignments`, `submission_comments` | `workflow.ReviewRound/ReviewAssignment/ReviewComment` |
| `edit_decisions`, `classes/decision/*` | `workflow.EditorDecision` + `workflow/services.py` |
| `queries`, `notes` (обсуждения) | `workflow.Query/QueryNote` |
| `event_log`, `notifications` | `workflow.EventLog/Notification` |
| Repo/Service-классы | `workflow/services.py`: вся бизнес-логика, вьюхи тонкие |
| `PKPLocale` + `.po` | `core/i18n.py`: тег `{% translate "key" param=... %}` |
| Smarty `{url}` | тег `{% jurl "page_op" args %}` |
| URL `/index.php/<journal>/<page>/<op>/<args>` | `/<journal>/<page>/<op>/<args>`: те же page/op |

## Что уже работает

**Публичный сайт** (тема по умолчанию 1:1): список журналов, главная журнала (описание,
объявления, текущий выпуск), архив выпусков с пагинацией, оглавление выпуска по разделам,
страница статьи (авторы, аффилиации, ORCID, DOI, ключевые слова, аннотация, библиография, гранки,
версии, лицензия CC с бейджем, мета-теги `citation_*` для Google Scholar), просмотр и скачивание
гранок, поиск (по тексту, автору, годам), «О журнале», «Отправка материалов», редакция, контакты,
политика конфиденциальности, объявления, категории, вход/выход, регистрация, сброс пароля,
профиль, переключение языка en/ru.

**Бэкенд (редакционный процесс)**:
- мастер подачи (раздел + чек-лист + копирайт → метаданные → файлы → соавторы → комментарий редактору → проверка и отправка);
- автоназначение редакторов раздела (или главных редакторов) при подаче;
- дашборд: «Назначенные мне», «Активные», «Архив», «Рецензии», «Мои статьи»; поиск и фильтр по этапу; уведомления;
- этапы Submission → Review → Copyediting → Production с решениями OJS: отправить на рецензию, пропустить рецензию, принять, отклонить, запросить правки, повторная рецензия, новый раунд, в производство, возвраты, отмена отклонения, рекомендации редактора «только с правом рекомендации»;
- раунды рецензирования, назначение рецензентов (сроки, тип: двойное слепое / слепое / открытое, сообщение), отмена и восстановление, «спасибо рецензенту», оценка рецензии, выбор файлов для рецензентов;
- рецензент: 4 шага, как в OJS (запрос: принять/отклонить с конфликтом интересов → правила → файлы + рецензия + рекомендация + вложения → готово);
- автор: страница статьи с решениями, видимыми рецензиями, загрузкой исправлений и обсуждениями;
- участники (назначение пользователей в группы на статью), обсуждения с файлами, журнал событий;
- вкладка «Публикация»: название и аннотация, метаданные, соавторы (порядок, контактное лицо), библиография, лицензия, выпуск, раздел, страницы, URL-путь, обложка, DOI, гранки (файл или внешняя ссылка);
- публикация: статья в неопубликованном выпуске получает статус Scheduled и публикуется вместе с выпуском; снятие с публикации; новые версии;
- выпуски: создание и редактирование, порядок статей, полные гранки выпуска, обложка, публикация, снятие с публикации, «текущий выпуск».

**Админка Django** (`/admin/`) временно заменяет настройки журнала, разделов, групп пользователей и сайта.

## Чего пока нет (следующие шаги)

- UI настроек журнала (сейчас через `/admin/`), навигационные меню, хайлайты
- Шаблоны писем OJS (`emails.po`) с переменными; сейчас простые тексты
- Подписки и оплата, DOI-регистрация (Crossref), OAI-PMH, экспорт/импорт (Native XML)
- Статистика (COUNTER/SUSHI), плагины, ORCID OAuth, полнотекстовый поиск по PDF
- REST API (бизнес-логика уже вынесена в `workflow/services.py`, поэтому DRF добавляется поверх)
- Бэкенд сейчас на простых шаблонах с `static/ojs/css/backend.css`; в OJS 3.5 это Vue-приложение, его можно заменить позже

## Лицензия

Проект — порт [Open Journal Systems](https://pkp.sfu.ca/software/ojs/) (Public Knowledge Project) на Django.
Шаблоны, стили и строки локализации взяты из OJS 3.5 и распространяются, как и OJS, под лицензией
GNU GPL v3 — см. [LICENSE](LICENSE).
