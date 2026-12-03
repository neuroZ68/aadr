# AADR review lenses

Each lens looks for one kind of problem. A finding names the passage (`quote`), says what is wrong (`note`), and, where it can without inventing anything, offers a replacement (`suggestion`). The letter in brackets numbers that lens's findings (G1, G2, and so on). Nine lenses are on by default; padding, organization, and actionability are off until the reader switches them on, because they suit some documents (procedures, drafts heading for a page limit) and not others.

Two principles hold across every lens. First, a finding is about the document, not the author, so the note describes the text ("the sentence stacks four hedges") rather than the writer. Second, a lens raises a problem only when fixing it would change what a reader understands, believes, or can do; a matter of taste is not a finding.

## Gaps (G), on

**Flag** information a reader needs to act on or trust the text that the document does not give: unstated values (doses, temperatures, sample sizes, dates, budgets), missing steps, undefined criteria (inclusion, success, stopping), unnamed owners or approvers, placeholders such as TODO, TBD, XX, or `[citation needed]`, and promised content that never appears ("details below").

**Do not flag** information that a stated reference provides, or detail below the level the document's genre needs.

**Write** the note as what is missing and why the reader needs it. Put the person or role who can fill it in `for` when the document names one. Never put an invented value in `suggestion`; describe the shape of the answer instead ("give the age range and the exclusion criteria").

## Defensive writing (D), on

Defensive writing protects the author instead of informing the reader: pre-emptive apologies, stacked hedges, reflexive disclaimers, self-weakening phrases, and rebuttals to objections nobody raised. It hands a reviewer the criticism before the claim has been made. This lens follows two open-source writing guides: [Kiterlin/anti-defensive-writing](https://github.com/Kiterlin/anti-defensive-writing), which separates calibrated uncertainty and positive scope statements from hedge stacking, and [Adkid-Zephyr/anti-defensive-writing-Skill](https://github.com/Adkid-Zephyr/anti-defensive-writing-Skill), whose principle is that a paper is a press conference rather than a project summary.

**Flag** apologies ("we apologize for", "unfortunately", "merely", "only a modest attempt"); more than one hedge on one claim ("may possibly suggest", "could potentially indicate"); scope stated as a denial ("we do not claim that our sample is representative") where a positive statement would do ("the sample covers..."); limitations placed in the abstract, opening, or conclusion where they dilute the main claim; and conclusions that end on self-criticism.

**Do not flag** a real limitation stated once in its proper place (Methods, Discussion, or Limitations), a caveat that carries information the reader needs (an assumption, a condition of validity, a safety boundary), or uncertainty matched to the evidence ("the data indicate", "in this sample").

**Write** a suggestion that keeps every fact and every necessary boundary and drops only the defensive layer. Calibrate rather than inflate: the fix for "might possibly help" is "helps, in this sample" when the evidence supports that, not "dramatically improves".

## Vague points (V), on

**Flag** statements that need a number, an example, or a name and have none: quantities ("several", "many", "a significant amount", "most"), time ("recently", "soon", "for hours"), change ("improves", "increases", "better") with no size or baseline, and abstract claims that could appear in any document in any field and still sound plausible.

**Do not flag** a vague word that a nearby sentence makes concrete, or a deliberate summary that the next paragraph unpacks.

**Write** what a precise version would need to contain. Offer a suggestion only when the document itself supplies the specifics.

## Fact check (F), on

**Flag** checkable claims that are wrong, out of date, or not verifiable: numbers, dates, names, units, quotations, attributions, and citations (wrong year, wrong journal, a paper that does not say what the sentence says it does). Check against the document's own references, files the reader gave you, and, when this session has web search and the reader has not said otherwise, primary or authoritative sources.

**Do not flag** a claim only because you are unsure of it; check it first. Disagreements inside the document belong to the inconsistencies lens.

**Write** the verdict in `verdict` (`contradicted`, `outdated`, or `unverified`), what the source says in the note, and the source itself in `sources`. Use `unverified` when you could not reach a source; say so plainly and never guess. Never cite something you have not read.

## Unsupported claims (S), on

**Flag** assertions that need evidence and have none (no citation, no data, no reasoning), and claims stronger than their evidence: causal language from correlational or planned work ("X causes Y"), universal words ("always", "never", "proves", "clearly"), and results stated before a study has run.

**Do not flag** common knowledge for the intended reader, or a claim the next sentence supports.

**Write** what support the claim needs, or a suggestion that matches the claim to the evidence. Leave a citation slot (`[cite]`) rather than naming a paper you have not checked.

## Inconsistencies (C), on

**Flag** places that disagree with each other: numbers (a sample of 24 in one section and 20 in another), names, units, dates, terms used for one thing (or one term used for two things), abbreviations defined twice, and a summary or abstract that no longer matches the body.

**Do not flag** intentional changes the text explains (a sample that shrinks after exclusions, with the reason given).

**Write** both places in the note and quote the one most likely to be wrong; if you cannot tell which is right, say so and leave `suggestion` empty.

## Undefined terms (T), on

**Flag** acronyms, symbols, and jargon used before they are defined or never defined, and terms beyond the intended reader of this document.

**Do not flag** abbreviations standard for the document's audience (DNA for biologists, SQL for engineers), or a term defined in a glossary the document points to.

**Write** the term, where it is first used, and, if the document makes the meaning clear, the expanded form to use on first mention.

## Logic and flow (L), on

**Flag** conclusions that do not follow from what precedes them, missing steps in an argument, methods that cannot answer the stated question (an unpaired test on paired data, an outcome that is never measured), circular reasoning, and paragraphs whose point is unclear.

**Do not flag** a disagreement with the author's position; flag only a gap in the reasoning that supports it.

**Write** the missing link or mismatch in one or two sentences, and a suggestion only when the fix needs no new facts.

## Cross-references (R), on

**Flag** references to figures, tables, sections, steps, appendices, equations, footnotes, or sources that do not exist, are numbered differently, or point to the wrong content, and in-text citations that have no matching entry in the reference list (or the reverse).

**Write** what the reference points to and what exists instead.

## Padding and repetition (P), off

**Flag** content that says again what the document has already said, filler openers ("It goes without saying", "In other words", "It is important to note"), and sentences that can go without losing anything.

**Do not flag** a deliberate summary at the start or end of a long section, or repetition a procedure needs for safety.

**Write** what can be cut, and a suggestion with the shorter version.

## Organization (O), off

**Flag** a main point buried late in its section or paragraph, content in the wrong section (results in Methods, methods in the Introduction), headings that do not describe what follows, and sections in an order that makes the reader jump back and forth.

**Write** where the content belongs, as a note; restructuring is the author's call, so suggest a move rather than rewriting it.

## Actionability (A), off

For procedures, protocols, instructions, and plans. **Flag** steps a reader cannot carry out as written: a missing actor (who does it), quantity (how much), timing (when, for how long), equipment or setting, acceptance criterion (how to tell it worked), or recovery (what to do if it fails), and words such as "appropriate", "as needed", or "suitable" that hide a decision.

**Write** what the person carrying out the step would have to ask, and a suggestion only when the document supplies the answer elsewhere.

## Custom lenses

A custom lens in `.aadr/config.json` carries `id`, a one- or two-letter `prefix` not used by another lens, `name`, `short`, and `instructions`. Apply its instructions exactly as you apply the lenses above: flag only what they describe, write notes about the text, and invent nothing.
