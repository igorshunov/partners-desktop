# Интеграция метода расчета и комплексное тестирование

[← к описанию репозитория](../../../README.md)

## Задание

Внедрить метод расчёта материалов в интерфейс (карточка или отдельный калькулятор) и показать результат на форме. Отладить: при некорректных данных (отрицательный размер, несуществующий ID типа) интерфейс не «падает», а обрабатывает возвращённое `-1` и выводит информативное сообщение. Проверить код: не более одной команды на строку, правильное именование, краткие комментарии только в неочевидных местах.

## Что сделано

- Отдельное окно «CRM: Калькулятор расхода материалов» (`MaterialCalculatorWindow`) открывается кнопкой
  «Калькулятор материалов» на главной форме: выпадающие списки типа продукции и типа материала (значения из БД
  с коэффициентом и процентом брака), поля количества, параметров 1 и 2; кнопка «Рассчитать» показывает расход
  крупным шрифтом.
- Метод вызывается с введёнными значениями; нечисловой ввод превращается в `None` и тоже даёт `-1`, поэтому
  окно не падает ни при каких данных.
- На `-1` окно вызывает `explain_material_error` и показывает сообщение с причиной и порядком действий
  («Параметры продукции должны быть положительными...», «Тип продукции с идентификатором 9999 не найден»);
  результат на форме заменяется прочерком.
- Недоступная СУБД — отдельное сообщение с пошаговой инструкцией.
- Проверка стиля: `ruff` (одна команда на строку, имена `snake_case`) без замечаний; закомментированного кода нет.

## Где в репозитории

- [app/ui/material_calculator_window.py](../../../app/ui/material_calculator_window.py) — окно калькулятора;
- [app/materials.py](../../../app/materials.py) — расчёт;
- [tests/test_ui.py](../../../tests/test_ui.py) — тесты калькулятора.

## Как проверить

Нужна база с демонстрационными данными: `scripts/dev_db.sh reset` и переменная окружения `PARTNERS_DSN` (см. [README репозитория](../../../README.md)).

Тесты калькулятора:

```console
$ uv run pytest tests/test_ui.py -v -k calculator
t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
c
a
l
c
u
l
a
t
o
r
_
s
h
o
w
s
_
t
h
e
_
r
e
s
u
l
t
 
P
A
S
S
E
D
 
 
 
 
 
 
 
 
 
 
 
 
 
 
 
 
[
 
6
4
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
1
0
-
-
2
-
3
-
П
а
р
а
м
е
т
р
ы
 
п
р
о
д
у
к
ц
и
и
 
д
о
л
ж
н
ы
 
б
ы
т
ь
 
п
о
л
о
ж
и
т
е
л
ь
н
ы
м
и
]
 
P
A
S
S
E
D
 
[
 
6
6
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
1
0
-
2
-
-
3
-
П
а
р
а
м
е
т
р
ы
 
п
р
о
д
у
к
ц
и
и
 
д
о
л
ж
н
ы
 
б
ы
т
ь
 
п
о
л
о
ж
и
т
е
л
ь
н
ы
м
и
]
 
P
A
S
S
E
D
 
[
 
6
8
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
1
0
-
0
-
3
-
П
а
р
а
м
е
т
р
ы
 
п
р
о
д
у
к
ц
и
и
 
д
о
л
ж
н
ы
 
б
ы
т
ь
 
п
о
л
о
ж
и
т
е
л
ь
н
ы
м
и
]
 
P
A
S
S
E
D
 
[
 
7
0
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
0
-
2
-
3
-
К
о
л
и
ч
е
с
т
в
о
 
п
р
о
д
у
к
ц
и
и
 
д
о
л
ж
н
о
 
б
ы
т
ь
 
ц
е
л
ы
м
 
ч
и
с
л
о
м
 
б
о
л
ь
ш
е
 
н
у
л
я
]
 
P
A
S
S
E
D
 
[
 
7
2
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
-
5
-
2
-
3
-
К
о
л
и
ч
е
с
т
в
о
 
п
р
о
д
у
к
ц
и
и
 
д
о
л
ж
н
о
 
б
ы
т
ь
 
ц
е
л
ы
м
 
ч
и
с
л
о
м
 
б
о
л
ь
ш
е
 
н
у
л
я
]
 
P
A
S
S
E
D
 
[
 
7
4
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
м
н
о
г
о
-
2
-
3
-
К
о
л
и
ч
е
с
т
в
о
 
п
р
о
д
у
к
ц
и
и
]
 
P
A
S
S
E
D
 
[
 
7
6
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
2
.
5
-
2
-
3
-
К
о
л
и
ч
е
с
т
в
о
 
п
р
о
д
у
к
ц
и
и
]
 
P
A
S
S
E
D
 
[
 
7
8
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
1
0
-
a
b
c
-
3
-
П
а
р
а
м
е
т
р
ы
 
п
р
о
д
у
к
ц
и
и
]
 
P
A
S
S
E
D
 
[
 
8
0
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
i
n
v
a
l
i
d
_
c
a
l
c
u
l
a
t
o
r
_
i
n
p
u
t
_
s
h
o
w
s
_
a
n
_
e
r
r
o
r
_
i
n
s
t
e
a
d
_
o
f
_
c
r
a
s
h
i
n
g
[
-
-
-
К
о
л
и
ч
е
с
т
в
о
 
п
р
о
д
у
к
ц
и
и
]
 
P
A
S
S
E
D
 
[
 
8
2
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
c
a
l
c
u
l
a
t
o
r
_
r
e
p
o
r
t
s
_
a
_
d
a
t
a
b
a
s
e
_
o
u
t
a
g
e
 
P
A
S
S
E
D
 
 
 
 
 
 
 
[
 
8
6
%
]


t
e
s
t
s
/
t
e
s
t
_
u
i
.
p
y
:
:
t
e
s
t
_
c
a
l
c
u
l
a
t
o
r
_
w
i
t
h
_
u
n
a
v
a
i
l
a
b
l
e
_
d
a
t
a
b
a
s
e
_
o
p
e
n
s
_
w
i
t
h
o
u
t
_
c
r
a
s
h
 
P
A
S
S
E
D
 
[
 
8
8
%
]
```

Сценарий (шаг 10):

```console
$ uv run python scripts/screenshots.py
Шаг 10. Калькулятор материалов: результат и обработка -1
  [ок] заголовок окна калькулятора
  [ок] Ламинат (1,2), брак 0,30 %: ceil(10·2·3·1,2·1,003) = 73
  [ок] для верных данных сообщений нет
  [ок] отрицательный параметр: расчёт вернул -1, показано окно Error
  [ок] результат сброшен, окно не упало
  [ок] количество 0: окно Error с причиной
  [ок] несуществующий ID типа: окно Error с причиной
  [ок] три ошибочных ввода — три окна Error, приложение работает
Сценарий выполнен: проверок 72, снимков 23
```

```console
$ uv run ruff check . && uv run ruff format --check .
All checks passed!
66 files already formatted
```

![Результат расчёта](20-калькулятор-результат.png)

![Ошибка: отрицательный параметр](21-калькулятор-ошибка-параметр.png)

## Результаты в этой папке

- [20-калькулятор-результат.png](20-калькулятор-результат.png) — верный расчёт;
- [21-калькулятор-ошибка-параметр.png](21-калькулятор-ошибка-параметр.png) — отрицательный параметр;
- [22-калькулятор-ошибка-количество.png](22-калькулятор-ошибка-количество.png) — количество 0;
- [23-калькулятор-ошибка-тип.png](23-калькулятор-ошибка-тип.png) — несуществующий идентификатор типа;
- [результат-тестов-окон.txt](результат-тестов-окон.txt) — вывод тестов окон;
- [результат-ruff.txt](результат-ruff.txt) — проверка стиля.
