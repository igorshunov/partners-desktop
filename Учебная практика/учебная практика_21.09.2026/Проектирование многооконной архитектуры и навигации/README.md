# Проектирование многооконной архитектуры и навигации

[← к описанию репозитория](../../../README.md)

## Задание

Приложение должно перестать быть одностраничным: нужна система переключения экранов, по которой менеджер перемещается без потери состояния и аварийных завершений. В проекте создать структуру из двух окон: `MainWindow` (главная форма со списком партнёров) и `PartnerEditWindow` (форма добавления и редактирования). Реализовать последовательный переход между ними: на главной форме кнопка «Добавить партнера» открывает второе окно; на форме редактирования кнопка «Назад» (или «Отмена») закрывает окно и возвращает пользователя на главную форму. У каждого окна свой уникальный заголовок (Window Title), строго отражающий текущее назначение, например «CRM: Реестр партнеров» и «CRM: Карточка партнера [Редактирование]».

## Что сделано

`MainWindow` ([app/ui/main_window.py](../../../app/ui/main_window.py)) и `PartnerEditWindow` ([app/ui/partner_edit_window.py](../../../app/ui/partner_edit_window.py)) — два отдельных класса. Кроме них есть `PartnerHistoryWindow` (история продаж) и окно калькулятора материалов, они открываются из той же главной формы.

### Схема переходов

```
MainWindow ── «Добавить партнера» ───────────────────► PartnerEditWindow  [Добавление]
           ── двойной щелчок по карточке / Enter / «Изменить» ► PartnerEditWindow  [Редактирование]
           ── «История продаж» ─────────────────────► PartnerHistoryWindow
           ── «Калькулятор материалов» ─────────────► окно калькулятора

 обратно на MainWindow:  «Назад», клавиша Esc или закрытие окна
 (в карточке при изменённых полях сначала показывается предупреждение)
```

### Уникальные заголовки окон

| Окно | Заголовок (`windowTitle`) |
|---|---|
| `MainWindow` | «CRM: Реестр партнеров» |
| `PartnerEditWindow`, добавление | «CRM: Карточка партнера [Добавление]» |
| `PartnerEditWindow`, редактирование | «CRM: Карточка партнера [Редактирование]» |
| `PartnerHistoryWindow` | «CRM: История реализации продукции — <название партнёра>» |
| окно калькулятора | «CRM: Калькулятор расхода материалов» |

### Как работает переход

- **Открытие.** «Добавить партнера» вызывает `MainWindow.open_add_window`, двойной щелчок по карточке, клавиша Enter и кнопка «Изменить» — `open_edit_window`; оба создают `PartnerEditWindow(partner_id, parent)` и показывают его методом `open()`. Идентификатор партнёра передаётся конструктору из главного окна; `None` означает режим добавления (это место помечено комментарием в коде).
- **Окно живёт, пока нужно.** Созданное окно сохраняется в атрибуте главного окна (`edit_window`, `history_window`, `calculator_window`): иначе Python удалил бы его сразу после `open()`.
- **Карточка — модальное окно** (`QDialog`, `setModal(True)`): пока она открыта, работа идёт в ней, а главное окно остаётся на экране с тем же содержимым.
- **Возврат.** Кнопка «Назад» связана с `reject()`. Esc и закрытие окна крестиком тоже вызывают `reject()`, поэтому все три способа ведут себя одинаково.
- **Предупреждение.** `PartnerEditWindow.reject()` сравнивает текущие значения полей с исходными (`has_unsaved_changes`). Поля не менялись — окно закрывается молча. Менялись — показывается окно Warning «Несохранённые изменения» с кнопками «Выйти без сохранения» и «Остаться»; ответ «Остаться» оставляет карточку открытой, «Выйти без сохранения» закрывает её, и в базу ничего не попадает.
- **Состояние главной формы не теряется.** При возврате без сохранения главное окно не перестраивается: остаются текст поиска и выделенная карточка. После «Сохранить» список перечитывается из базы, и добавленный или изменённый партнёр выделяется.
- **Без аварийных завершений.** Если партнёра удалили, пока список был на экране, открытие карточки даёт сообщение «Партнёр не найден» и обновление списка; если база недоступна — сообщение Error с пошаговой инструкцией, а приложение продолжает работать (подробнее — в задании про сообщения).

## Где в репозитории

- [app/ui/main_window.py](../../../app/ui/main_window.py) — `MainWindow`, методы `open_add_window`, `open_edit_window`, `show_edit_window`, `open_history_window`;
- [app/ui/partner_edit_window.py](../../../app/ui/partner_edit_window.py) — `PartnerEditWindow`, метод `reject`;
- [app/ui/dialogs.py](../../../app/ui/dialogs.py) — предупреждение `confirm_discard_changes`;
- [tests/test_ui.py](../../../tests/test_ui.py) — тесты окон.

## Как проверить

Нужна база с данными задания «Инфраструктура данных и ETL (База данных в 3NF)», 68810 (команды — в [README репозитория](../../../README.md)). Руками: `uv run python -m app` → «Добавить партнера» → ввести любой символ в поле → «Назад» → предупреждение → «Остаться», затем «Назад» → «Выйти без сохранения» → главная форма на месте.

Тесты окон (из корня репозитория; окна создаются в режиме offscreen, блокирующие окна сообщений заменены записывающим помощником `app/ui/testing.py`, который запоминает вид, заголовок и текст сообщения):

```bash
uv run pytest tests/test_ui.py -v
```

<!-- вывод: результат-тестов-окон.txt голова=36 хвост=8 -->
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
...
tests/test_ui.py::test_history_button_without_selection_does_nothing PASSED [ 91%]
tests/test_ui.py::test_history_of_a_vanished_partner_is_not_opened PASSED [ 93%]
tests/test_ui.py::test_delete_of_a_vanished_partner_refreshes_the_list PASSED [ 94%]
tests/test_ui.py::test_history_window_reports_a_database_outage_on_reload PASSED [ 96%]
tests/test_ui.py::test_missing_logo_file_gives_an_empty_pixmap PASSED    [ 98%]
tests/test_ui.py::test_recorder_can_capture_a_picture_of_the_message PASSED [100%]

============================== 58 passed in 1.90s ==============================
```
<!-- /вывод -->

Навигацию проверяют эти тесты (полный список с результатами — в [результат-тестов-окон.txt](результат-тестов-окон.txt)):

| Тест | Что проверяет |
|---|---|
| `test_add_mode_opens_an_empty_card_and_saves_to_the_database` | «Добавить партнера» открывает пустую карточку с заголовком «[Добавление]»; после сохранения окно закрыто, список обновлён |
| `test_edit_mode_loads_the_card_and_updates_the_row` | «Изменить» открывает карточку с заголовком «[Редактирование]» и данными этого партнёра |
| `test_double_click_opens_the_card_of_that_partner` | двойной щелчок открывает карточку именно этого партнёра |
| `test_enter_key_opens_the_card_of_the_current_partner` | Enter открывает карточку текущего партнёра |
| `test_back_without_changes_closes_silently` | «Назад» без изменений закрывает окно без сообщений |
| `test_back_with_changes_warns_and_can_be_cancelled` | «Назад» при изменённых полях показывает Warning; «Остаться» оставляет карточку, «Выйти без сохранения» закрывает |
| `test_closing_the_window_with_changes_also_warns` | закрытие окна крестиком при изменениях тоже предупреждает |
| `test_history_window_receives_the_partner_id` | «История продаж» открывает окно истории выбранного партнёра |
| `test_history_button_without_selection_does_nothing` | без выбранной карточки переход не происходит |
| `test_card_of_a_vanished_partner_is_not_opened`, `test_history_of_a_vanished_partner_is_not_opened` | удалённый партнёр: сообщение вместо падения |

Снимки получены сценарием `uv run python scripts/screenshots.py` (без вывода на экран; полоса заголовка с иконкой и названием окна дорисована на снимке, потому что в режиме offscreen система рамку окна не рисует). Ход сценария — [docs/proofs/результат-сценария.txt](../../../docs/proofs/результат-сценария.txt), шаги 4 и 7.

Первое окно — `MainWindow`:

![Главное окно](01-главное-окно-список-партнеров.png)

Второе окно, открытое кнопкой «Добавить партнера»:

![Карточка партнёра, добавление](04-карточка-добавление-пустая.png)

«Назад» при изменённых полях — предупреждение Warning:

![Предупреждение при «Назад»](16-предупреждение-несохранённые-изменения.png)

## Результаты в этой папке

- [01-главное-окно-список-партнеров.png](01-главное-окно-список-партнеров.png) — первое окно, `MainWindow`;
- [04-карточка-добавление-пустая.png](04-карточка-добавление-пустая.png) — второе окно `PartnerEditWindow`, открытое кнопкой «Добавить партнера»;
- [16-предупреждение-несохранённые-изменения.png](16-предупреждение-несохранённые-изменения.png) — «Назад» при изменённых полях;
- [результат-тестов-окон.txt](результат-тестов-окон.txt) — полный вывод тестов окон.

## Примечания

- В задании кнопка возврата названа «Назад» (или «Отмена»): сделана одна кнопка «Назад»; Esc и закрытие окна работают как она.
- Карточка — модальный диалог поверх главной формы, а не окно, которое заменяет главное: так не нужно хранить состояние главной формы отдельно, оно просто остаётся на месте, пока карточка открыта.
- Заголовки окон приведены из задания: для главной формы выбран пример «CRM: Реестр партнеров», для карточки — «CRM: Карточка партнера [Добавление]» и «[Редактирование]».
