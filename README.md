# Сборщик правок

**Авиахакатон «ИИ-вызовы» · кейс Т1 · команда CLODEX**

Норматив допускает зазор до **0,4 мм**, регламент — до **0,7 мм**. «Сборщик правок» находит оба требования, показывает исходные цитаты и передаёт расхождение эксперту. Вердикт и приоритет источника определяют правила. Языковую модель можно подключить для пояснений.

![Разбор расхождения в требованиях к зазору](assets/finding.png)

[Открыть демокомплект](https://github.com/PavelFr8/avia-hachaton-t1-docs/tree/main/corpus/synthetic/demo) · [Правила выбора правки](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/decision-logic.md)

[Посмотреть статичное демо](docs/demo/index.html)

## Что получает эксперт

После загрузки двух демонстрационных документов система сформировала **8 карточек**. Эксперт видит номера пунктов, сопоставляет требования и фиксирует решение. Итог доступен в JSON, HTML и DOCX.

![Результаты локальной проверки двух документов](assets/review.png)

## Проверка на архиве Росавиации

В контрольном прогоне команда обработала **107 PDF · 780 страниц**. При сверке **1 538 цитат** ошибок в цитировании не обнаружено. [Протокол и условия проверки](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/eval/checkpoint/README.md)

## Команда и вклад

Александр Копылов, Павел Кудинов, Максим Столповский, Егор Киселёв.

**Павел Кудинов** реализовал детерминированный анализ требований и добавил тесты правил на документных примерах. Изменения затронули модуль анализа, API и адаптеры. [Коммит 1d77764](https://github.com/PavelFr8/avia-hachaton-t1-docs/commit/1d777643bea598d67f2cfd0c230a82e58217d9e6)

## Локальный запуск

Потребуются Git и Docker с Compose версии 2.24 или выше. По умолчанию анализ выполняется локально. Ключ внешней модели для запуска не требуется.

1. Склонируйте репозиторий и перейдите в каталог проекта.

   ```sh
   git clone https://github.com/PavelFr8/avia-hachaton-t1-docs.git
   cd avia-hachaton-t1-docs
   ```

2. Соберите и запустите приложение.

   ```sh
   docker compose up --build -d
   ```

3. Откройте [локальное приложение](http://localhost:8080). На странице «Документы» нажмите «Попробовать на примере» или загрузите свои TXT, Markdown, DOCX, PDF либо XLSX и нажмите «Запустить анализ». В демонстрационном комплекте откройте находку по зазору и сравните п. 4.1 норматива с п. 3.1 регламента. [Файлы демо и ожидаемый результат](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/corpus/synthetic/demo/README.md)

Для остановки выполните `docker compose down` в каталоге проекта. Загруженные документы и история проверок сохраняются в томе Docker.

<details>
<summary>Запуск без Docker</summary>

Потребуются `make`, `uv`, Python 3.12 и Node.js 22.12 или новее с npm. Для распознавания сканов установите Tesseract с языковыми пакетами `rus` и `eng`. Из корня репозитория выполните команды по порядку.

```sh
make install
LLM_MODE=off make run
```

Откройте [приложение на порту 5173](http://localhost:5173). Для остановки нажмите Ctrl+C. Команда `make check` запускает проверки проекта. [Инструкция для разработки](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/development.md)

</details>

## Документация и материалы

- [Техническая документация команды (DOCX)](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/technical-documentation.docx)
- [Презентация решения команды (PPTX)](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/Т1_Сборщик_правок–CLODEX.pptx)
- [Сценарий выступления по слайдам](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/pitch.md)
- [Презентация кейса от организаторов (PPTX)](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/Презентация%20Сборщик%20правок.pptx)
- [Правила сравнения и выбора правки](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/decision-logic.md)
- [Реестр 107 исходных PDF Росавиации](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/corpus/real/archive-2026-12-05/Реестр.csv) и [демонстрационные выписки](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/corpus/real/README.md)
- [Методика проверки и наборы данных](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/eval/README.md)
- [Инструкции для агентов](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/AGENTS.md), [шаблон постановки задачи](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/development.md#10-как-поставить-задачу-агенту) и [журнал проверок при разработке](https://github.com/PavelFr8/avia-hachaton-t1-docs/blob/main/docs/integration-log.md)
