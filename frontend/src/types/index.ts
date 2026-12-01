export type Role = 'ADMIN' | 'EXAM_AUTHORITY' | 'SETTER' | 'REVIEWER' | 'AUDITOR' | 'RELEASE_AUTHORITY'
export interface User { id: number; username: string; full_name: string; roles: Role[] }
export interface Paged<T> { items: T[]; total: number }
export interface QuestionRow {
  id: number; question_code: string; status: string; subject_code: string; subject_name: string; topic_name: string; topic_id: number
  difficulty: 'EASY' | 'MEDIUM' | 'HARD'; marks: number; content_hash: string; current_version_no: number
  exposure_score?: number; exposure_level?: string; quality_score?: number; creator_id?: number; row_version?: number; created_at: string
}
export interface Exam {
  examination_id: number; name: string; exam_date: string; status: string; num_questions: number; total_marks: number; auth_threshold: number
  candidates: number; valid_candidates: number; approvals: number; released_at: string | null
}
export interface Taxonomy {
  subjects: { id: number; code: string; name: string }[]
  topics: { id: number; subject_id: number; name: string }[]
  institutions: { id: number; code: string; name: string }[]
}
