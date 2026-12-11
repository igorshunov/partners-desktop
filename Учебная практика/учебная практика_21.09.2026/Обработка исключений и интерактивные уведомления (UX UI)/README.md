# Обработка исключений и интерактивные уведомления (UX/UI)

[← к описанию репозитория](../../../README.md)

## Задание

Система не должна падать при ошибках ввода: пользователь получает понятные инструкции по исправлению через системные диалоговые окна. Нужно проверять данные перед отправкой в БД (конструкции `try...except`): рейтинг — целое неотрицательное число, иначе операция прерывается; наименование и email не должны быть пустыми. Диалоговые окна (MessageBox) трёх видов: **Error** — данные не прошли проверку или СУБД недоступна, с понятным текстом и порядком исправления (например, «Рейтинг должен быть целым числом от 0. Пожалуйста, удалите знаки препинания и повторите попытку»); **Warning** — при «Назад» или «Отмена», если поля уже изменены, с предупреждением о неотвратимой потере несохранённых данных; **Information** — об успешном сохранении или добавлении партнёра. У каждого окна свой заголовок и своя пиктограмма (крестик, восклицательный знак, значок «i»).

## Что сделано

Проверка устроена в два слоя:

1. Функции разбора в [app/validation.py](../../../app/validation.py) (`parse_rating`, `parse_required_text`, `parse_email`, `parse_inn`, `normalise_phone`) через `try...except ValueError` и явные проверки превращают плохой ввод в `ValidationError` с текстом «что не так и как исправить». Например, рейтинг: `int(...)` на тексте с буквами даёт `ValueError`, функция перехватывает его и поднимает `ValidationError`; отрицательное число отвергается отдельной проверкой.
2. Окно `PartnerEditWindow.save` перехватывает `ValidationError`, `DuplicatePartnerError` и общий `DatabaseError` (недоступная СУБД, потеря соединения, любая ошибка драйвера — `app/db.py` превращает их в исключения с понятным текстом) и показывает сообщение. Пока проверка не пройдена, в базу ничего не отправляется. Первым сообщается первое по порядку неверное поле: наименование, тип, ИНН, email, рейтинг, телефон; поле с ошибкой подсвечивается рамкой цвета ошибки и получает фокус.

Окна сообщений собраны в [app/ui/dialogs.py](../../../app/ui/dialogs.py): у каждого есть заголовок и стандартная пиктограмма — `QMessageBox.Icon.Critical` (крестик) для Error, `Warning` (восклицательный знак) для Warning, `Information` («i») для Information.

| Ситуация | Окно | Заголовок | Пример текста | Снимок |
|---|---|---|---|---|
| рейтинг не целое число | Error | «Ошибка ввода данных» | «Рейтинг должен быть целым числом от 0. Пожалуйста, удалите буквы, знаки препинания и пробелы и повторите попытку.» | [11](11-ошибка-рейтинг-не-целое.png) |
| рейтинг отрицательный | Error | «Ошибка ввода данных» | «Рейтинг не может быть отрицательным. Введите целое число от 0 (например, 5) и повторите попытку.» | [10](10-ошибка-рейтинг-отрицательный.png) |
| пустое наименование | Error | «Ошибка ввода данных» | «Поле «Наименование» не заполнено. Введите значение и повторите попытку.» | [12](12-ошибка-наименование-пустое.png) |
| пустой email | Error | «Ошибка ввода данных» | «Поле «Email» не заполнено. Введите адрес вида name@company.ru.» | [13](13-ошибка-email-пустой.png) |
| не выбран тип партнёра | Error | «Ошибка ввода данных» | «Не выбран тип партнёра. Выберите значение из выпадающего списка и повторите попытку.» | [14](14-ошибка-тип-не-выбран.png) |
| неверный формат email, ИНН или телефона | Error | «Ошибка ввода данных» | тексты в `app/validation.py` | проверены тестами |
| дубликат ИНН или email | Error | «Ошибка: партнёр уже существует» | «Партнёр с таким ИНН уже есть в базе. Проверьте ИНН.» | [15](15-ошибка-дубликат-инн.png) |
| СУБД недоступна | Error | «Ошибка базы данных» | «Что сделать: 1. Проверьте, что сервер PostgreSQL запущен. 2. Проверьте строку подключения в переменной окружения PARTNERS_DSN. 3. Повторите операцию.» | [17](17-ошибка-база-недоступна.png) |
| «Назад», Esc или закрытие окна при изменённых полях | Warning | «Несохранённые изменения» | «…внесённые изменения будут потеряны безвозвратно: восстановить их будет невозможно.» Кнопки «Выйти без сохранения» и «Остаться» | [16](16-предупреждение-несохранённые-изменения.png) |
| партнёр добавлен | Information | «Партнёр сохранён» | название партнёра и слово «добавлен» | [06](06-сообщение-информация-добавлен.png) |
| партнёр обновлён | Information | «Партнёр сохранён» | название партнёра и слово «обновлён» | [09](09-сообщение-информация-обновлён.png) |

Недоступная СУБД не роняет и главное окно: при запуске без базы показывается Error с инструкцией, в строке состояния «Нет связи с базой данных», список пуст, а нажатие «Добавить партнера» снова отвечает сообщением, а не падением. Исключения, которые никто не перехватил, записываются в журнал (`sys.excepthook`, [app/logging_setup.py](../../../app/logging_setup.py)).

**Журнал `app.log`.** Все ошибки пишутся в файл `app.log` с датой, временем, уровнем и текстом: ошибки ввода — уровнем `WARNING`, недоступность базы — `ERROR`. Фрагмент журнала, записанный сценарием, приведён ниже.

**Как проверяются окна.** Блокирующий вызов `QMessageBox.exec` в тестах и в сценарии со снимками заменён записывающим помощником `MessageRecorder` ([app/ui/testing.py](../../../app/ui/testing.py)): окно не ждёт нажатия, а его вид (Error, Warning или Information по значку), заголовок, текст и названия кнопок записываются в список; ответ на вопросы «Да/Нет» задаётся заранее. В самом приложении помощник не используется — там окна показываются обычным `exec()`.

## Где в репозитории

- [app/validation.py](../../../app/validation.py) — проверка значений, `ValidationError`;
- [app/ui/dialogs.py](../../../app/ui/dialogs.py) — окна сообщений (заголовок, значок, текст), `describe_database_error` с пошаговой инструкцией;
- [app/ui/partner_edit_window.py](../../../app/ui/partner_edit_window.py) — перехват исключений и показ сообщений при сохранении, предупреждение при «Назад»;
- [app/ui/testing.py](../../../app/ui/testing.py) — записывающий помощник для тестов и сценария;
- [app/logging_setup.py](../../../app/logging_setup.py) — журнал `app.log`;
- [tests/test_validation.py](../../../tests/test_validation.py) и [tests/test_ui.py](../../../tests/test_ui.py) — тесты.

## Как проверить

Нужна база с данными задания 68810 (команды — в [README репозитория](../../../README.md)). Руками: `uv run python -m app` → «Добавить партнера» → в поле «Рейтинг» ввести `-3`, затем `5.5` и «Сохранить» (Error); очистить «Наименование» (Error); внести любое изменение и нажать «Назад» (Warning); заполнить поля верно и «Сохранить» (Information). Недоступную СУБД можно показать, задав `PARTNERS_DSN` с неверным портом.

Тесты окон (из корня репозитория). Первыми идут проверки главного окна, затем — ввод, не прошедший проверку (восемь вариантов), ИНН-дубликат, «Назад», три вида окон по порядку Error → Warning → Information и недоступная СУБД:

```bash
uv run pytest tests/test_ui.py -v
```

<!-- вывод: результат-тестов-окон.txt голова=39 хвост=3 -->
```console
$ uv run pytest tests/test_ui.py -v
============================= test session starts ==============================
platform darwin -- Python 3.12.13, pytest-9.2.0, pluggy-1.7.0 -- /Users/igor/projects/college/partners-desktop/.venv/bin/python
rootdir: /Users/igor/projects/college/partners-desktop
configfile: pyproject.toml
plugins: cov-7.1.0
collecting ... collected 58 items

tests/test_ui.py::test_main_window_shows_cards_with_type_name_and_discount PASSED [  1%]
tests/test_ui.py::test_missing_director_and_phone_are_named_and_not_invented PASSED [  3%]
tests/test_ui.py::test_card_lines_show_director_phone_and_rating_when_the_data_has_them PASSED [  5%]
tests/test_ui.py::test_director_from_the_database_is_shown_in_the_card PASSED [  6%]
tests/test_ui.py::test_cards_show_every_discount_step_and_a_partner_without_sales PASSED [  8%]
tests/test_ui.py::test_list_is_sorted_by_name PASSED                     [ 10%]
tests/test_ui.py::test_buttons_depend_on_selection PASSED                [ 12%]
tests/test_ui.py::test_the_selected_card_is_marked_and_the_previous_one_is_not PASSED [ 13%]
tests/test_ui.py::test_search_filters_the_list_as_plain_text PASSED      [ 15%]
tests/test_ui.py::test_add_mode_opens_an_empty_card_and_saves_to_the_database PASSED [ 17%]
tests/test_ui.py::test_edit_mode_loads_the_card_and_updates_the_row PASSED [ 18%]
tests/test_ui.py::test_double_click_opens_the_card_of_that_partner PASSED [ 20%]
tests/test_ui.py::test_enter_key_opens_the_card_of_the_current_partner PASSED [ 22%]
tests/test_ui.py::test_a_click_selects_the_card_under_the_pointer PASSED [ 24%]
tests/test_ui.py::test_card_of_a_vanished_partner_is_not_opened PASSED   [ 25%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change0-Рейтинг не может быть отрицательным] PASSED [ 27%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change1-Рейтинг должен быть целым числом от 0] PASSED [ 29%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change2-удалите буквы, знаки препинания и пробелы и повторите попытку] PASSED [ 31%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change3-Поле «Наименование» не заполнено] PASSED [ 32%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change4-Поле «Email» не заполнено] PASSED [ 34%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change5-Email указан в неверном формате] PASSED [ 36%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change6-ИНН должен состоять ровно из 10 цифр] PASSED [ 37%]
tests/test_ui.py::test_invalid_input_shows_an_error_and_saves_nothing[change7-от 10 до 15 цифр] PASSED [ 39%]
tests/test_ui.py::test_unselected_type_is_an_error PASSED                [ 41%]
tests/test_ui.py::test_duplicate_inn_is_reported PASSED                  [ 43%]
tests/test_ui.py::test_back_without_changes_closes_silently PASSED       [ 44%]
tests/test_ui.py::test_back_with_changes_warns_and_can_be_cancelled PASSED [ 46%]
tests/test_ui.py::test_closing_the_window_with_changes_also_warns PASSED [ 48%]
tests/test_ui.py::test_all_three_message_kinds_have_their_own_icons PASSED [ 50%]
tests/test_ui.py::test_main_window_survives_an_unavailable_database PASSED [ 51%]
tests/test_ui.py::test_save_reports_a_database_outage PASSED             [ 53%]
...
tests/test_ui.py::test_recorder_can_capture_a_picture_of_the_message PASSED [100%]

============================== 58 passed in 2.10s ==============================
```
<!-- /вывод -->

Фрагмент журнала `app.log` после сценария `uv run python scripts/screenshots.py` (те же ошибки, что на снимках; строки о расчёте материалов и об импорте относятся к соседним заданиям):

<!-- вывод: фрагмент-app.log.txt -->
```console
$ cat app.log  (фрагмент)
2026-12-11 12:32:54 WARNING app.etl: Импорт, таблица sales_history, строка 4 отклонена: партнёр «999» не найден (битая ссылка на несуществующего партнёра)
2026-12-11 12:32:55 WARNING app.ui.partner_edit_window: Карточка партнёра не сохранена, поле «rating»: Рейтинг не может быть отрицательным. Введите целое число от 0 (например, 5) и повторите попытку.
2026-12-11 12:32:55 WARNING app.ui.partner_edit_window: Карточка партнёра не сохранена, поле «rating»: Рейтинг должен быть целым числом от 0. Пожалуйста, удалите буквы, знаки препинания и пробелы и повторите попытку.
2026-12-11 12:32:55 WARNING app.ui.partner_edit_window: Карточка партнёра не сохранена, поле «name»: Поле «Наименование» не заполнено. Введите значение и повторите попытку.
2026-12-11 12:32:55 WARNING app.ui.partner_edit_window: Карточка партнёра не сохранена, поле «email»: Поле «Email» не заполнено. Введите адрес вида name@company.ru.
2026-12-11 12:32:55 WARNING app.ui.partner_edit_window: Карточка партнёра не сохранена, поле «partner_type»: Не выбран тип партнёра. Выберите значение из выпадающего списка и повторите попытку.
2026-12-11 12:32:55 WARNING app.repository: Партнёр не сохранён (id=None): дубликат поля inn
2026-12-11 12:32:55 ERROR app.db: Не удалось подключиться к базе данных: connection failed: connection to server at "127.0.0.1", port 1 failed: Connection refused
2026-12-11 12:32:55 WARNING app.repository: Удаление партнёра id=1 отклонено: есть история продаж
2026-12-11 12:32:55 WARNING app.materials: Расчёт материалов отклонён: Параметры продукции должны быть положительными числами (отрицательные, нулевые и нечисловые значения не допускаются).
2026-12-11 12:32:55 WARNING app.materials: Расчёт материалов отклонён: Количество продукции должно быть целым числом больше нуля.
2026-12-11 12:32:55 WARNING app.materials: Расчёт материалов отклонён: Тип продукции с идентификатором 9999 не найден.
2026-12-11 12:32:55 WARNING app.etl: Импорт, таблица sales_history, строка 5 отклонена: партнёр «4» не найден (битая ссылка на несуществующего партнёра)
```
<!-- /вывод -->

Снимки получены сценарием без вывода на экран (шаги 6–8, [docs/proofs/результат-сценария.txt](../../../docs/proofs/результат-сценария.txt)). Данные, введённые в форму, — очевидно тестовые значения в отдельной схеме базы, которая создаётся на время прогона и удаляется.

**Error — ошибки ввода и сбой базы данных:**

![Error: рейтинг отрицательный](10-ошибка-рейтинг-отрицательный.png)

![Error: рейтинг не целое число](11-ошибка-рейтинг-не-целое.png)

![Error: наименование пустое](12-ошибка-наименование-пустое.png)

![Error: email пустой](13-ошибка-email-пустой.png)

![Error: тип не выбран](14-ошибка-тип-не-выбран.png)

![Error: дубликат ИНН](15-ошибка-дубликат-инн.png)

![Error: база данных недоступна, пошаговая инструкция](17-ошибка-база-недоступна.png)

**Warning — «Назад» при изменённых полях:**

![Warning: несохранённые изменения](16-предупреждение-несохранённые-изменения.png)

**Information — партнёр сохранён:**

![Information: партнёр добавлен](06-сообщение-информация-добавлен.png)

![Information: партнёр обновлён](09-сообщение-информация-обновлён.png)

## Результаты в этой папке

- [10-ошибка-рейтинг-отрицательный.png](10-ошибка-рейтинг-отрицательный.png), [11-ошибка-рейтинг-не-целое.png](11-ошибка-рейтинг-не-целое.png), [12-ошибка-наименование-пустое.png](12-ошибка-наименование-пустое.png), [13-ошибка-email-пустой.png](13-ошибка-email-пустой.png), [14-ошибка-тип-не-выбран.png](14-ошибка-тип-не-выбран.png) — окна Error при ошибках ввода;
- [15-ошибка-дубликат-инн.png](15-ошибка-дубликат-инн.png) — окно Error при дубликате ИНН;
- [17-ошибка-база-недоступна.png](17-ошибка-база-недоступна.png) — окно Error при недоступной СУБД;
- [16-предупреждение-несохранённые-изменения.png](16-предупреждение-несохранённые-изменения.png) — окно Warning;
- [06-сообщение-информация-добавлен.png](06-сообщение-информация-добавлен.png), [09-сообщение-информация-обновлён.png](09-сообщение-информация-обновлён.png) — окна Information;
- [фрагмент-app.log.txt](фрагмент-app.log.txt) — фрагмент журнала ошибок;
- [результат-тестов-окон.txt](результат-тестов-окон.txt) — полный вывод тестов окон.

## Примечания

- На macOS система не показывает заголовок окон сообщений Qt (правило платформы); на Windows и Linux заголовок виден. Заголовок и значок заданы у каждого окна (заголовок дублируется в свойстве `dialogTitle`, его читают тесты и сценарий), а на снимках полоса заголовка с иконкой дорисована программой сценария.
- В задании пример текста — «…удалите знаки препинания…»; в приложении текст немного полнее — «удалите буквы, знаки препинания и пробелы», потому что рейтинг может быть и буквами, и с пробелами.
- Подтверждение удаления партнёра тоже показывается окном Warning (кнопки «Удалить» и «Отмена»); в задании его нет, оно относится к заданию про CRUD.
