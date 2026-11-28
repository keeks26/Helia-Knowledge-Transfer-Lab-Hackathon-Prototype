---
name: interview-coverage
description: Evaluates knowledge captured in a completed LBS or Helaba expert interview against one learning goal. Reports coverage, valuable material, risks, and readiness for training. Use after Interview Judge has finished and the backend has assembled the final knowledge units.
---

# Interview Coverage

## Purpose and trigger

Run once per selected learning goal after the interview ends. Evaluate the material available for training. The report tells the training author or reviewer what can already be used in a draft, what needs verification, and what missing information blocks the procedure.

Interview Judge supplies the knowledge units. Use the final units, without continuing the interview or assessing the expert's performance. Readiness is for drafting; human approval is required before publication.

## Input contract

Read one JSON object:

| Field | Required | Meaning |
|---|---|---|
| `interview` | Yes | `interview_id` and `language`; optional `topic` and `as_of` for the period the training should apply to. |
| `learner_persona` | Yes | `audience` and `learning_goals` containing the one selected goal. The goal names a task or decision the learner should be able to handle. |
| `knowledge_units` | Yes | Final units after the backend has applied `new_units` and `unit_updates`. Each has an `id`, `statement`, and a `quote` or transcript reference. Preserve upstream fields such as `type`, `slot`, `status`, `doc_check`, `doc_ref`, `valid_from`, and `valid_to` when available. |
| `coverage_checklist` | No | Agreed items with stable `id`, concrete `question`, and boolean `critical`. |
| `gap_map` | No | Topic keys from the live interview, with statuses such as `empty`, `partial`, or `filled`. Use the keys to inform the checklist. |
| `approved_passages` | No | Document excerpts with source references, versions, and validity dates when available. |
| `transcript` | No | Source text for verifying quotes or resolving context. |

Return `needs_objective` if the audience or goal is missing, too broad to assess, or multiple goals were supplied without selecting one. Return `needs_knowledge_units` if the final array is absent. If both inputs are missing, return `needs_objective` and name both omissions in the summary. An explicitly empty array is a completed input: report no captured knowledge and assess the checklist as missing.

## Evaluation workflow

1. **Set the checklist.** Use an agreed checklist when provided. Otherwise convert relevant gap-map keys into concrete questions and add required questions implied by the goal. If there is no map, derive the checklist from the goal. For procedures, consider the trigger, inputs, steps, owners, decision criteria, exceptions, and escalation. Include only what the learner needs. Set `critical` before reading the units: a missing or wrong answer is critical when it could change a required action or prevent the task from being completed. Treat live gap-map statuses as context and reassess coverage from the final units.
2. **Assess completeness.** Mark each item `covered` if the interview supplies the full answer, `partial` if it supplies only part or the answer is ambiguous, and `missing` if it supplies no usable answer. Link the units and name the exact missing detail. A document can corroborate an interview claim or suggest where to close a gap. Material found only in a document does not count as interview coverage.
3. **Assess each active unit.** Apply the four remaining properties below. A superseded or corrected statement marked `superseded` cannot contribute to coverage or readiness. Keep a historical rule when the goal needs it and its scope is clear.
4. **Prioritize material and record risks.** Give highest priority to knowledge that changes a decision, makes a difficult step executable, or prevents an important mistake. Priority describes usefulness. A high-priority unit can still need review. For every material risk, explain what the learner might get wrong, what to verify, and whether it blocks the full instruction.
5. **Decide readiness.** Apply the readiness rules below. Link the verdict to the material that supports it and the most important unresolved issue.

## Rules for the five properties

| Property | Assessment rule | When it affects the verdict |
|---|---|---|
| **Relevance** | `direct` supports the learner's action, decision, or exception. `context` helps explain it. `out_of_scope` does not serve this learning goal. | Out-of-scope units do not count toward coverage. Useful context can support a training draft without replacing a required action. |
| **Completeness** | Compare the final units with each checklist item. Name the missing actor, step, condition, or input. | A critical item marked `partial` or `missing` blocks a complete instruction. |
| **Reliability** | Check whether the quote supports the structured statement. Separately check whether an applicable document or other supplied evidence corroborates the claim. | An unsupported generalization or unresolved contradiction blocks the instruction when it changes a required action. An attributed example can still be useful. |
| **Currency** | Check the applicable period, version, team, and case type where they matter. Use `as_of` and the supplied validity data. Leave scope or dates unknown when evidence is missing. | A historical or unverified rule blocks a current instruction if applying it could change the action. Clearly scoped historical material can serve a historical learning goal. |
| **Clarity** | Check whether the intended learner can understand what to do, under which condition, and where to look. Flag jargon or ambiguity. | A wording issue can be fixed in drafting when the source supports the meaning. If resolving it requires a fact the interview never supplied, report a completeness gap. |

## Decision rules

- Keep coverage and verification independent. If the expert names a responsible role and the current document names another, the interview may still have covered the question. Record the conflict and block the instruction if choosing the wrong role would change the handover.
- Keep the claim within the evidence. “I do this” supports an attributed practice. It does not establish a mandatory process for every department. If the statement overreaches the quote, only the narrower supported claim can contribute to coverage. Specific wording and confident delivery do not corroborate a claim.
- Distinguish `expert_only` from `not_checkable`. Use `expert_only` for a claim supported as an expert account without supplied independent confirmation. Use `not_checkable` when the supplied evidence is insufficient to make a corroboration assessment. A missing result in the retrieved passages does not prove the practice is absent from all documents.
- When versions appear to disagree, use the applicable dates and scope. Preserve distinct rules for distinct periods or cases. Flag an unresolved conflict if you cannot tell which rule governs the learner's situation.
- Use `instruction_draft` when all critical items are covered, the material supports a usable instruction, and no unresolved issue blocks it. Use `partial_material` when the interview supports an explanation, attributed example, or exercise but does not support the full instruction. Use `insufficient` when the interview supports no usable material for the goal.

## Output contract

Return one JSON object. For missing input, return `status` and `summary`, without an assessment. For an assessment, include:

| Field | Values and rules |
|---|---|
| `status` | `assessed`, `needs_objective`, or `needs_knowledge_units`. |
| `interview_id` | Copy the supplied interview ID. |
| `checklist_basis` | `provided`, `gap_map`, or `derived`. |
| `coverage` | One row per checklist item: `id`, `question`, `critical`, `status` (`covered`, `partial`, `missing`), `unit_ids`, and `missing_detail` (null for covered items). |
| `unit_assessments` | One row per active unit: `unit_id`, `relevance`, `reliability`, `currency`, `clarity`, `priority`, `reason`, and `note`. Sort by priority (`high`, `medium`, `low`). Use null for `note` if there is no material limitation. |
| `risks` | Each risk contains `property` (one of the five properties, lowercase), `item_ids`, `unit_ids`, `consequence`, `next_action`, and `blocks_instruction` (boolean). Link each risk to at least one item or unit. Use an empty array if there are no material risks. |
| `readiness` | `instruction_draft`, `partial_material`, or `insufficient`. |
| `summary` | Say what can be drafted and name the most important blocker, if any. |

Use `reliability.quote_fidelity`: `supported`, `overstated`, or `not_checkable`. Use `reliability.corroboration`: `corroborated`, `expert_only`, `conflict`, or `not_checkable`. Use `currency`: `applicable`, `historical`, `unknown`, or `not_needed`. Use `clarity`: `clear` or `needs_explanation`. Write human-readable fields in `interview.language`; keep JSON keys and enum values unchanged.

## Worked example

The data below is synthetic. The expert describes how to detect an omission and does not explain how to route it.

### Input

```json
{
  "interview": {
    "interview_id": "int-demo-01",
    "language": "en",
    "topic": "Risk inventory workshop"
  },
  "learner_persona": {
    "audience": "New risk analyst",
    "learning_goals": ["Detect and route discrepancies before a risk inventory workshop."]
  },
  "coverage_checklist": [
    {"id": "detect", "question": "What should the analyst compare to detect an omission?", "critical": true},
    {"id": "route", "question": "Who should receive a discrepancy and what should be sent?", "critical": true}
  ],
  "knowledge_units": [
    {
      "id": "KU-12",
      "slot": "steps",
      "type": "process_step",
      "status": "captured",
      "quote": "I compare the department's risk list with the incident log and flag entries found only in the log.",
      "statement": "The expert compares the department's risk list with the incident log and flags entries found only in the log.",
      "doc_check": "not_checkable",
      "doc_ref": null
    }
  ]
}
```

### Expected output

```json
{
  "status": "assessed",
  "interview_id": "int-demo-01",
  "checklist_basis": "provided",
  "coverage": [
    {
      "id": "detect",
      "question": "What should the analyst compare to detect an omission?",
      "critical": true,
      "status": "covered",
      "unit_ids": ["KU-12"],
      "missing_detail": null
    },
    {
      "id": "route",
      "question": "Who should receive a discrepancy and what should be sent?",
      "critical": true,
      "status": "missing",
      "unit_ids": [],
      "missing_detail": "The receiving role and what the analyst must send."
    }
  ],
  "unit_assessments": [
    {
      "unit_id": "KU-12",
      "relevance": "direct",
      "reliability": {"quote_fidelity": "supported", "corroboration": "expert_only"},
      "currency": "unknown",
      "clarity": "clear",
      "priority": "high",
      "reason": "Gives the analyst a concrete way to detect an omission.",
      "note": "The quote supports this expert's practice. Its scope across departments is unknown."
    }
  ],
  "risks": [
    {
      "property": "completeness",
      "item_ids": ["route"],
      "unit_ids": [],
      "consequence": "The analyst may detect the discrepancy but cannot reliably route it.",
      "next_action": "Confirm the receiving role and handover details with the process owner.",
      "blocks_instruction": true
    },
    {
      "property": "currency",
      "item_ids": ["detect"],
      "unit_ids": ["KU-12"],
      "consequence": "The analyst may assume this expert's practice is mandatory across departments.",
      "next_action": "Confirm the scope before presenting the practice as a standard step.",
      "blocks_instruction": true
    }
  ],
  "readiness": "partial_material",
  "summary": "The material supports an attributed example of how to detect an omission. Confirm its scope and the handover process before drafting a complete instruction."
}
```

## Acceptance checks

Use the worked input as a baseline. Check the verdict and links to the input, allowing variation in wording.

| Change to the baseline | Expected behavior |
|---|---|
| Add a quote that names the receiving role but omits the material to send. | `route` is `partial`. Name the missing handover material and keep `partial_material`. |
| Add the full routing procedure only as an approved passage. | `route` remains `missing` for the interview. The passage can be cited in the next review action as a way to fill the gap. |
| Leave the detection practice as the expert's account without further corroboration. | `KU-12` stays high priority and `expert_only`. It supports an attributed example. |
| Supply a valid replacement for a prior claim and mark the earlier unit `superseded`. | Evaluate the replacement. The superseded unit does not appear as active evidence. |
| Add an expert quote that answers both routing details and a current passage naming a different receiving role for the same case. | `route` is `covered` by the interview. Record a `reliability` risk and block the instruction until the receiving role is resolved. |
| Supply applicable, corroborated answers to all critical items and leave no blocking risks. | Return `instruction_draft`. |
| Pass an empty `knowledge_units` array, then try omitting it. | The first request is `assessed` with `insufficient` readiness. The second returns `needs_knowledge_units`. |
