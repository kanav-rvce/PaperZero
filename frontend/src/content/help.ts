// Plain-language explanations shared by several screens.
export const STATUS_HELP = 'Question life cycle: Draft (saved by the setter, not yet sent) → Submitted → Identity verified (the database confirmed it was not altered; waiting for reviewers) → Technical review → Subject review → Difficulty review → Approved → Available for examination (in the vault). Other outcomes: Revision required (setter must fix it), Rejected, Quarantined (blocked for security reasons).'
export const DIFFICULTY_HELP = 'How hard the question is: Easy, Medium or Hard. Examination blueprints ask for a fixed number of each.'
export const SUBJECT_HELP = 'The academic subject the question belongs to, such as Mathematics or Physics.'
export const HASH_HELP = 'A SHA-256 fingerprint of the question. If even one character changed, the fingerprint would no longer match, so tampering is detected.'
export const EXPOSURE_HELP = 'A 0-100 estimate of how likely a question has been seen by too many people, based on how many viewed it, how often, unusual access and security alerts. Low 0-30, Medium 31-60, High 61-80, Critical 81-100.'
export const STAGE_HELP = 'Every question passes three reviews in order: Technical (is it correct?), Subject (does it fit the syllabus?) and Difficulty (is the level right?). A different reviewer handles each stage.'
export const SEVERITY_HELP = 'How serious the event is, from Info and Notice (routine) through Warning and Alert up to Critical.'
export const MARKS_HELP = 'Points awarded for a correct answer.'
