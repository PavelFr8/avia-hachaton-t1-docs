"""Экспорт отчёта в HTML (один файл, стили внутри). Владелец — Максим."""

from jinja2 import Environment, select_autoescape

from sbornik.adapters.exporters.report import ReportView

_TEMPLATE = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Сборщик правок · {{ report.run_id }}</title>
<style>
  :root { --text: #03182b; --muted: #4b5d70; --border: #d5e0ec;
    --primary: #0059aa; --accent: #00adeb; --soft: #ebf2fa;
    --conflict: #b3261e; --conflict-soft: #ffece9;
    --ok: #146c4a; --ok-soft: #e3f4ec; --warn: #7f530f;
    --warn-soft: #fbf1de; --mark: #fff1a8; }
  body { font: 15px/1.5 system-ui, sans-serif; color: var(--text);
    max-width: 960px; margin: 0 auto; padding: 24px; }
  h1 { font-size: 24px; margin: 0 0 4px; }
  h2 { font-size: 18px; margin: 32px 0 8px; }
  .muted { color: var(--muted); }
  .note { background: var(--warn-soft); color: var(--warn);
    border-radius: 8px; padding: 10px 14px; margin: 16px 0; }
  table { border-collapse: collapse; width: 100%; margin: 8px 0; }
  th, td { text-align: left; padding: 6px 8px;
    border-bottom: 1px solid var(--border); vertical-align: top; }
  article { border: 1px solid var(--border); border-top-width: 4px;
    border-radius: 10px; padding: 16px 20px; margin: 16px 0;
    page-break-inside: avoid; }
  article[data-verdict="conflict"] { border-top-color: var(--conflict); }
  article[data-verdict="compatible"] { border-top-color: var(--ok); }
  article[data-verdict="version"] { border-top-color: var(--primary); }
  article[data-verdict="insufficient_data"] { border-top-color: var(--warn); }
  .badge { display: inline-block; font-weight: 600; font-size: 13px;
    padding: 2px 10px; border-radius: 999px; background: var(--soft); }
  article[data-verdict="conflict"] .badge {
    background: var(--conflict-soft); color: var(--conflict); }
  article[data-verdict="compatible"] .badge {
    background: var(--ok-soft); color: var(--ok); }
  h3 { font-size: 17px; margin: 8px 0; }
  .quotes { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .quote { border: 1px solid var(--border); border-radius: 8px;
    padding: 10px 12px; }
  .quote mark { background: var(--mark); }
  .expert { background: var(--warn-soft); border-radius: 8px;
    padding: 10px 14px; }
  .proposal { background: var(--ok-soft); border-radius: 8px;
    padding: 10px 14px; }
  del { color: var(--conflict); }
  ins { color: var(--ok); text-decoration: none; font-weight: 600; }
  ol.trace { padding-left: 20px; }
  dl { display: grid; grid-template-columns: max-content 1fr;
    gap: 4px 16px; margin: 8px 0; }
  dt { color: var(--muted); }
  dd { margin: 0; }
  @media (max-width: 640px) { .quotes { grid-template-columns: 1fr; } }
</style>
</head>
<body>
<h1>Отчёт по сверке документов</h1>
<p class="muted">Запуск {{ report.run_id }} · дата анализа
  {{ report.analysis_date }} · сформирован {{ report.generated_at }} ·
  LLM: {{ report.llm_mode }}, вердикты с LLM и без —
  {{ report.llm_invariance }}</p>
<p class="note">{{ report.disclaimer }}</p>

<h2>Документы</h2>
<table>
  <tr><th>Файл</th><th>Обозначение</th><th>Тип и уровень</th>
    <th>Дата редакции</th></tr>
  {% for file_name, designation, label, date in report.documents %}
  <tr><td>{{ file_name }}</td><td>{{ designation }}</td>
    <td>{{ label }}</td><td>{{ date }}</td></tr>
  {% endfor %}
</table>

{% if report.sources %}
<h3>Источники документов</h3>
<ul>
  {% for name, details in report.sources %}
  <li><strong>{{ name }}</strong> · {{ details }}</li>
  {% endfor %}
</ul>
{% endif %}

<h2>Итог</h2>
<table>
  {% for label, count in report.counts %}
  <tr><td>{{ label }}</td><td>{{ count }}</td></tr>
  {% else %}
  <tr><td>Находок нет</td><td>0</td></tr>
  {% endfor %}
</table>

{% if report.groups %}
<h2>Сводка по требованиям</h2>
{% for group in report.groups %}
<h3>{{ group.subject }}</h3>
<p>{{ group.reason }}</p>
<table>
  <tr><th>Файл и пункт</th><th>Уровень</th>
      <th>Значение</th><th>Действие</th></tr>
  {% for row in group.rows %}
    <tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
  {% endfor %}
</table>
{% endfor %}
{% endif %}
<h2>Находки</h2>
{% for f in report.findings %}
<article data-verdict="{{ f.verdict_code }}">
  <span class="badge">{{ f.verdict }}</span>
  <span class="muted">{{ f.subtype }} · {{ f.type }}
    {%- if f.severity %} · критичность {{ f.severity }}{% endif %}
    · {{ f.finding_id }}</span>
  <h3>{{ f.title }}</h3>
  <div class="quotes">
    {% for q in f.quotes %}
    <div class="quote">
      <strong>{{ q.caption }}</strong> · {{ q.file_name }}
      <div class="muted">{{ q.document }} · {{ q.location }}</div>
      <p><mark>{{ q.quote }}</mark></p>
    </div>
    {% endfor %}
  </div>
  <dl>
    <dt>Решающее условие</dt><dd>{{ f.decisive_condition }}</dd>
    <dt>Правило</dt><dd>{{ f.rule or "—" }}</dd>
    {% if f.winner %}<dt>Приоритет</dt><dd>{{ f.winner }}</dd>{% endif %}
    <dt>Уверенность</dt><dd>{{ f.confidence }}
      · {{ "с участием LLM" if f.llm_used else "без LLM" }}</dd>
  </dl>
  {% if f.requires_expert %}
  <div class="expert">
    <strong>Требуется решение эксперта.</strong> {{ f.expert_reason }}
    {% if f.hints %}<ul>{% for h in f.hints %}<li>{{ h }}</li>
      {% endfor %}</ul>{% endif %}
    {% if f.missing_data %}<p>Не хватает:
      {{ f.missing_data | join("; ") }}</p>{% endif %}
  </div>
  {% endif %}
  {% if f.proposal %}
  <div class="proposal">
    <strong>Предложенная правка.</strong>
    {% if f.replace_from and f.replace_to %}
    <del>{{ f.replace_from }}</del> → <ins>{{ f.replace_to }}</ins>
    {% endif %}
    <p>{{ f.proposal }}</p>
  </div>
  {% endif %}
  <p><strong>Путь решения.</strong> {{ f.explanation }}</p>
  <ol class="trace">
    {% for mark, title, detail in f.trace %}
    <li>{{ mark }} <strong>{{ title }}.</strong> {{ detail }}</li>
    {% endfor %}
  </ol>
  <p><strong>Решение эксперта:</strong>
    {{ f.decision or "ещё не принято" }}</p>
</article>
{% endfor %}
</body>
</html>
"""

_environment = Environment(autoescape=select_autoescape(default=True))
_template = _environment.from_string(_TEMPLATE)


def export_html(report: ReportView) -> str:
    return _template.render(report=report)
