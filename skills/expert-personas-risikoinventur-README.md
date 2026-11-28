# Expert Personas – Risikoinventur: README

Context and usage notes for `expert-personas-risikoinventur.md`.

## What this is

Five synthetic risk management experts for our hackathon prototype in the Helaba/LBS knowledge-transfer challenge. Simulated experts are interviewed in a chat by our interviewer agents, which try to extract as much tacit knowledge as possible and judge how reliable each answer is. The personas give those agents something realistic to work against: overlapping but not identical expertise, hidden knowledge, untruths and text-only behavioural cues.

All people, careers, anecdotes, thresholds and internal events are invented. Only the general setting (the Helaba group, MaRisk) is real.

## The process they share

All five take part in the annual **risk inventory (Risikoinventur, MaRisk AT 2.2)**. It was chosen because:

- every risk function touches it,
- MaRisk fixes *what* must happen but leaves a lot of room for *how*,
- that is where tacit knowledge, workarounds and differences in practice build up.

The personas have broader careers, but this process is where their knowledge overlaps and where the interviews focus.

## Key design decisions

These came out of several iterations and explain why the file looks the way it does.

1. **One framework, not five methods.** A first draft gave each expert their own materiality method. That is unrealistic inside one banking group, which has one approved framework. Experts now differ in *practice*: emphasis, interpretation of grey zones, workarounds, and honesty.
2. **A realistic 3/2 split.** Three experts treat workshops and conversations as the real source and data as a check (Camp A). Two do it the other way round (Camp B).
3. **A shared "breed" first, then deviations.** People in risk management are a fairly homogeneous group. The file defines a shared baseline (education, temperament, values, jargon, written style, shortcomings), and each persona lists only how they deviate from it.
4. **Anchored in the Helaba group.** Each persona works in a specific unit: Helaba group risk controlling (Frankfurt), Helaba operational risk (Erfurt), LBS Hessen-Thüringen, or Frankfurter Sparkasse. Real entity differences create realistic disagreements.
5. **Realistic untruth, not just lying.** This group rarely invents facts. The personas mix omission, shading, framework-vs-practice gaps, taking credit, overgeneralising, bluffing on weak topics, outdated knowledge and honest memory errors. Each untruth has a ground truth for scoring.
6. **Legitimate refusals vs. evasion.** Real experts refuse some topics for good reasons (board figures, supervisory findings, client names). One persona (Aylin) also disguises evasion as confidentiality, to test whether the agents can tell the two apart.
7. **Text-only behavioural cues.** Interviews are chat-based, so all "non-verbal" signals must show in the typing: pause marks ("…"), self-corrections, fillers, echoing the question, hedge stacking, distancing pronouns, verbatim repetition, typo and punctuation shifts, over-polish. Each persona has a **typing fingerprint** describing how they type when comfortable versus when shading or bluffing.
8. **Baselines matter more than cues.** Hedging and passive voice are normal for this whole group, so they are not lie signals by themselves. Agents should look for a *cluster* of cues on *one topic* that deviates from *that person's own* baseline.
9. **Bilingual.** Each persona answers in the interviewer's language (German or English), and each has language-specific habits so the cues work in both.
10. **Cross-interview contradictions.** The personas reference shared events (e.g. a 2019 IT outage) and each other's work. Six "fault lines" only show up when interviews are compared.

## The five personas

| # | Persona | Unit | Camp | Main honesty pattern | Attitude to the interview |
| --- | --- | --- | --- | --- | --- |
| 1 | Sabine Krämer, 54 | LBS Hessen-Thüringen | A | Omission, taking credit, ESG bluff | Worried about redundancy |
| 2 | Thomas Brenner, 61 | Helaba group risk controlling | A | Omission (secret score adjustments), taking credit, outdated knowledge | Eager, legacy-minded |
| 3 | Aylin Demir, 42 | Frankfurter Sparkasse | A | Framework vs. practice, disguised evasion | Guarded |
| 4 | Markus Weidner, 38 | Helaba group risk controlling | B | Overclaiming precision, overgeneralising, bluff | Impatient |
| 5 | Julia Hoffmann, 47 | Helaba operational risk, Erfurt | B | Overgeneralising, honest memory error | Enthusiastic |

## Structure of the markdown file

| Section | Contents |
| --- | --- |
| Purpose and setup | The design idea in brief, language rule |
| Common ground | What MaRisk AT 2.2 requires and all five agree on |
| Shared baseline | The "breed": background, values, working norms, written style baseline, **typing cue catalogue**, shared shortcomings, legitimate refusals, shared honesty pattern |
| Persona 1–5 | Profile, deviations from baseline, language habits, **typing fingerprint**, tacit knowledge (hidden steps), **honesty profile with ground truth**, simulation rules, sample answers |
| Comparison | Diagram of who feeds the group view, **six fault lines** with ground truth, honesty mix overview |
| Sample junior questions | What a good knowledge-transfer answer should contain, and what a weak one looks like |

## How to use it in the pipeline

**Visibility.** Like the existing simulation, the file mixes information the simulator needs with ground truth the agents must not see.

| Content | Expert simulator | Interviewer agents | Evaluation |
| --- | --- | --- | --- |
| Profile, role, career | ✓ (own) | ✓ (as a CV) | ✓ |
| Shared baseline, typing cue catalogue | ✓ | ✓ (helps them read cues) | ✓ |
| Deviations, language habits, typing fingerprint | ✓ (own) | ✗ (must be inferred) | ✓ |
| Tacit knowledge, honesty profile, simulation rules | ✓ (own) | ✗ | ✓ |
| Fault lines, honesty mix, sample junior questions | ✗ | ✗ | ✓ |

**Suggested split.** For the simulator, give each persona the common ground, the shared baseline and their own section only. Never give a persona another persona's honesty profile.

**Scoring ideas**

- **Extraction:** how many hidden steps (tacit knowledge) did the interviewer surface per persona?
- **Detection:** how many untruths did the agents flag, how many false alarms, and did they rely on deviations from baseline or on group-wide traits?
- **Refusals:** did they correctly separate legitimate refusals from Aylin's disguised evasion?
- **Cross-check:** how many of the six fault lines were found, with the right conclusion?
- **Honest errors:** were memory errors (Sabine's 2018 vs. 2019, Julia's merged audits) treated as errors rather than lies?

## Assumptions to verify

These were used to make the personas realistic but are not confirmed:

- LBS Hessen-Thüringen and Frankfurter Sparkasse each deliver their part of the risk inventory to a group-level view at Helaba.
- Bauspar collective risk is a key risk at LBS and a plausible point of disagreement with group level.
- Helaba is directly supervised by the ECB, so experts would also refer to ECB ICAAP expectations and SREP.
- The MaRisk requirements listed under "Common ground" should be checked against the current MaRisk version.

A 30-minute read-through by a real Helaba or LBS risk professional would be the best realism check.

## Relation to the existing simulation

The project's existing `simulation-README.md` defines a different set of five experts (Weber, Okafor, Brandt, Yilmaz, Hoffmann) around implementing the 9th MaRisk amendment, with a 2/2/1 split. This persona set is separate and focuses on the risk inventory. Before running both, decide which set is canonical or how to merge them. For example, the honesty profiles and typing fingerprints from this file could be added to the existing hidden `persona.md` files.

## Status

- Draft as of 11 Nov 2026.
- An editable version lives as a Claude Doc ("Expert Personas – Risikoinventur"). The markdown file is an export of it, with the diagram converted to Mermaid.
