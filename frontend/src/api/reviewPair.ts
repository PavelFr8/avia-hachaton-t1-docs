// Данные получены парсером TXT из first-run-examples.zip.
import type { Claim, Document, DocumentText } from './types'

export const reviewPair: { document: Document; text: DocumentText; claim: Claim }[] = [
  {
    "document": {
      "doc_id": "DOC-006",
      "file_name": "september.txt",
      "format": "txt",
      "designation": "РТО-01",
      "doc_type": "regulation",
      "priority_level": 3,
      "version_date": "2026-09-15",
      "supersedes": [],
      "status": "unknown",
      "sha256": "154c4046264bda58a09c6db1262e93dca4cc436df8c1a3b0d986c99fac4a34c2",
      "created_for_testing": true,
      "header_span": {
        "doc_id": "DOC-006",
        "clause": "header",
        "clause_label": "шапка документа",
        "line": 1,
        "start": 0,
        "end": 107,
        "quote": "created_for_testing: true\nОбозначение: РТО-01\nТип документа: внутренний регламент\nДата редакции: 15.09.2026"
      },
      "metadata_edited": false,
      "warnings": [],
      "ocr_pages": []
    },
    "text": {
      "doc_id": "DOC-006",
      "source_text": "created_for_testing: true\nОбозначение: РТО-01\nТип документа: внутренний регламент\nДата редакции: 15.09.2026\n\n4.2 Гидроаккумулятор ГА-12. Требования для самолётов RRJ-95B.\n4.2.1 Интервал осмотра — не реже одного раза в 12 месяцев.\n",
      "clauses": [
        {
          "clause_id": "4.2",
          "doc_id": "DOC-006",
          "label": "п. 4.2",
          "title": "Гидроаккумулятор ГА-12. Требования для самолётов RRJ-95B.",
          "start": 113,
          "end": 170,
          "line": 6
        },
        {
          "clause_id": "4.2.1",
          "doc_id": "DOC-006",
          "label": "п. 4.2.1",
          "parent_id": "4.2",
          "start": 177,
          "end": 229,
          "line": 7
        }
      ]
    },
    "claim": {
      "claim_id": "CLM-0021",
      "doc_id": "DOC-006",
      "span": {
        "doc_id": "DOC-006",
        "clause": "4.2.1",
        "clause_label": "п. 4.2.1",
        "line": 7,
        "start": 177,
        "end": 229,
        "quote": "Интервал осмотра — не реже одного раза в 12 месяцев."
      },
      "kind": "quantity",
      "entity": "гидроаккумулятор ГА-12",
      "entity_key": "гидроаккумулятор га-12",
      "attribute": "периодичность осмотра",
      "attribute_key": "периодичность осмотра",
      "action": "осмотр",
      "dimension": "calendar_time",
      "value": {
        "kind": "range",
        "high": 12.0,
        "low_inclusive": true,
        "high_inclusive": true,
        "unit": "месяц",
        "base_high": 12.0,
        "base_unit": "month",
        "periodic": true,
        "approximate": false,
        "raw": "не реже одного раза в 12 месяцев"
      },
      "scope": {
        "aircraft": [
          "RRJ-95B"
        ],
        "engine": [],
        "mode": [],
        "environment": [],
        "phase": [],
        "unresolved": [],
        "raw": [
          "для самолётов RRJ-95B"
        ]
      },
      "references": [],
      "extraction_method": "rule:qty_not_less_often",
      "extraction_confidence": 0.85,
      "warnings": []
    }
  },
  {
    "document": {
      "doc_id": "DOC-007",
      "file_name": "october.txt",
      "format": "txt",
      "designation": "РТО-02",
      "doc_type": "regulation",
      "priority_level": 3,
      "version_date": "2026-10-12",
      "supersedes": [],
      "status": "unknown",
      "sha256": "4186b13461c91427778424b436a6d5f15632b9dc4ab81dbbd2acf69d3d2afd1d",
      "created_for_testing": true,
      "header_span": {
        "doc_id": "DOC-007",
        "clause": "header",
        "clause_label": "шапка документа",
        "line": 1,
        "start": 0,
        "end": 107,
        "quote": "created_for_testing: true\nОбозначение: РТО-02\nТип документа: внутренний регламент\nДата редакции: 12.10.2026"
      },
      "metadata_edited": false,
      "warnings": [],
      "ocr_pages": []
    },
    "text": {
      "doc_id": "DOC-007",
      "source_text": "created_for_testing: true\nОбозначение: РТО-02\nТип документа: внутренний регламент\nДата редакции: 12.10.2026\n\n7.1 Для самолётов RRJ-95B. Гидроаккумулятор ГА-12.\n7.1.1 Периодичность осмотра — не реже раза в 24 месяца.\n",
      "clauses": [
        {
          "clause_id": "7.1",
          "doc_id": "DOC-007",
          "label": "п. 7.1",
          "title": "Для самолётов RRJ-95B. Гидроаккумулятор ГА-12.",
          "start": 113,
          "end": 159,
          "line": 6
        },
        {
          "clause_id": "7.1.1",
          "doc_id": "DOC-007",
          "label": "п. 7.1.1",
          "parent_id": "7.1",
          "start": 166,
          "end": 215,
          "line": 7
        }
      ]
    },
    "claim": {
      "claim_id": "CLM-0028",
      "doc_id": "DOC-007",
      "span": {
        "doc_id": "DOC-007",
        "clause": "7.1.1",
        "clause_label": "п. 7.1.1",
        "line": 7,
        "start": 166,
        "end": 215,
        "quote": "Периодичность осмотра — не реже раза в 24 месяца."
      },
      "kind": "quantity",
      "entity": "гидроаккумулятор ГА-12",
      "entity_key": "гидроаккумулятор га-12",
      "attribute": "периодичность осмотра",
      "attribute_key": "периодичность осмотра",
      "action": "осмотр",
      "dimension": "calendar_time",
      "value": {
        "kind": "range",
        "high": 24.0,
        "low_inclusive": true,
        "high_inclusive": true,
        "unit": "месяц",
        "base_high": 24.0,
        "base_unit": "month",
        "periodic": true,
        "approximate": false,
        "raw": "не реже раза в 24 месяца"
      },
      "scope": {
        "aircraft": [
          "RRJ-95B"
        ],
        "engine": [],
        "mode": [],
        "environment": [],
        "phase": [],
        "unresolved": [],
        "raw": [
          "Для самолётов RRJ-95B"
        ]
      },
      "references": [],
      "extraction_method": "rule:qty_not_less_often",
      "extraction_confidence": 0.85,
      "warnings": []
    }
  }
]
