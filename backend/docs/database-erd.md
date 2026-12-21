# DOXA – Entity-Relationship Diagram

> Status: **IMPLEMENTED on 2026-12-21** – migrations `d3e5f7a9b1c2`, `e4f6a8b0c2d4`, `f7a9b1c3d5e6`, `b2d4f6a8c0e1` (steps 3-4 reshape) applied to Neon (head `b2d4f6a8c0e1`). Matches [database-schema.md](database-schema.md) exactly.

Every line in the diagrams corresponds to a real foreign key. Notation:
`||` exactly one · `|o` zero or one · `o{` zero or many · `|{` one or many.
Nullable foreign keys are drawn with `|o` on the referenced side.

## 1. Core recruitment flow (readable version)

Only the business chain. Actor columns that point to `users` (created_by, reviewed_by…) are left out here and shown in §2.

```mermaid
erDiagram
    users ||--o| candidate_profiles : "has (user_id UNIQUE)"
    candidate_profiles ||--o{ candidate_documents : uploads
    candidate_profiles ||--o{ applications : submits
    candidate_documents ||--o{ applications : "CV used (composite FK)"
    applications |o--o{ candidate_documents : "supporting docs (composite FK)"

    users ||--o{ recruitment_requests : "requested_by"
    recruitment_requests ||--o{ job_postings : "one active"
    job_postings ||--o{ job_posting_versions : "versions"
    job_posting_versions ||--o{ channel_plans : "channel plans"
    job_postings ||--o{ applications : receives

    applications ||--o{ screening_reviews : "screened by"
    applications ||--o{ interviews : has
    interviews ||--o{ evaluations : "assigned evaluators"
    users ||--o{ evaluations : "evaluator_id"
    applications ||--|{ application_status_history : "status log"

    users ||--o{ notifications : "recipient_id"
    applications |o--o{ notifications : about
    interviews |o--o{ notifications : about
    recruitment_requests |o--o{ notifications : about
```

## 2. Complete diagram (all 13 tables, all columns, all foreign keys)

```mermaid
erDiagram
    users {
        uuid id PK
        varchar email UK
        varchar first_name
        varchar last_name
        varchar phone "nullable"
        userrole role
        varchar department "nullable, staff only"
        varchar hashed_password
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    candidate_profiles {
        uuid id PK
        uuid user_id FK,UK
        varchar location
        varchar linkedin_url "nullable"
        varchar portfolio_url "nullable"
        varchar headline "nullable"
        text summary "nullable"
        smallint years_of_experience "nullable"
        educationlevel highest_education_level "nullable"
        jsonb skills
        timestamptz created_at
        timestamptz updated_at
    }

    candidate_documents {
        uuid id PK
        uuid candidate_id FK
        documenttype document_type
        uuid application_id FK "nullable, composite with candidate_id"
        varchar original_filename
        varchar storage_key UK
        varchar mime_type
        bigint size_bytes
        char checksum_sha256
        text extracted_text "nullable, full-text indexed"
        boolean is_archived
        timestamptz uploaded_at
    }

    recruitment_requests {
        uuid id PK
        varchar title
        varchar description
        requestreason reason
        text responsibilities
        jsonb required_skills
        varchar department
        integer number_of_positions
        uuid requested_by FK
        recruitmentrequeststatus status
        varchar hr_comment "nullable"
        uuid reviewed_by FK "nullable"
        timestamptz reviewed_at "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    job_postings {
        uuid id PK
        uuid recruitment_request_id FK "one active per request"
        jobpostingstatus status
        uuid current_version_id FK "composite with id, nullable"
        uuid channel_plan_id FK "composite with current_version_id, nullable"
        timestamptz submitted_at "nullable"
        text hr_comment "nullable"
        uuid hr_decided_by FK "nullable"
        timestamptz hr_decided_at "nullable"
        jsonb required_document_types
        timestamptz application_deadline "nullable until published"
        timestamptz published_at "nullable"
        uuid published_by FK "nullable"
        timestamptz closed_at "nullable"
        jsonb evaluation_rubric "nullable, by manager"
        uuid rubric_prepared_by FK "nullable"
        timestamptz rubric_prepared_at "nullable"
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    job_posting_versions {
        uuid id PK
        uuid posting_id FK
        smallint version_no "UK with posting"
        postingversionsource source
        uuid base_version_id FK "nullable, same posting"
        text instruction "nullable"
        jsonb content "AI JobPosting"
        varchar title
        varchar language
        jsonb terms
        jsonb missing
        boolean ready
        reviewdecision decision
        text decision_comment "nullable"
        uuid decided_by FK "nullable"
        timestamptz decided_at "nullable"
        int tokens
        uuid created_by FK
        timestamptz created_at
    }

    channel_plans {
        uuid id PK
        uuid posting_version_id FK
        text strategy_note
        jsonb warnings
        jsonb channels "ai_caption kept, final_caption edited"
        reviewdecision decision
        text decision_comment "nullable"
        uuid decided_by FK "nullable"
        timestamptz decided_at "nullable"
        int tokens
        uuid created_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    applications {
        uuid id PK
        uuid job_posting_id FK "UK with candidate_id"
        uuid candidate_id FK
        uuid cv_document_id FK "composite with candidate_id"
        applicationstatus status
        timestamptz submitted_at
        text recruiter_summary "nullable"
        hiringdecision manager_decision "nullable"
        uuid manager_decision_by FK "nullable"
        timestamptz manager_decision_at "nullable"
        text manager_comment "nullable"
        uuid decided_by FK "nullable"
        timestamptz decided_at "nullable"
        text decision_comment "nullable"
        timestamptz updated_at
    }

    screening_reviews {
        uuid id PK
        uuid application_id FK
        uuid reviewer_id FK
        screeningresult result
        smallint score "nullable"
        text comments "nullable"
        timestamptz created_at
    }

    interviews {
        uuid id PK
        uuid application_id FK "UK with round_number"
        smallint round_number
        interviewtype interview_type
        jsonb skills_to_assess
        interviewmode interview_mode
        timestamptz scheduled_start
        timestamptz scheduled_end
        varchar location "nullable"
        varchar meeting_link "nullable"
        interviewstatus status
        text candidate_instructions "nullable"
        text cancellation_reason "nullable"
        uuid scheduled_by FK
        timestamptz created_at
        timestamptz updated_at
    }

    evaluations {
        uuid id PK
        uuid interview_id FK "UK with evaluator_id"
        uuid evaluator_id FK
        evaluationstatus status
        smallint overall_score "nullable"
        jsonb criteria_scores "nullable"
        evaluationrecommendation recommendation "nullable"
        text comments "nullable"
        uuid assigned_by FK
        timestamptz assigned_at
        timestamptz submitted_at "nullable"
        timestamptz updated_at
    }

    application_status_history {
        uuid id PK
        uuid application_id FK
        applicationstatus from_status "nullable"
        applicationstatus to_status
        uuid changed_by FK "nullable"
        text comment "nullable"
        timestamptz changed_at
    }

    notifications {
        uuid id PK
        uuid recipient_id FK
        notificationtype notification_type
        varchar title
        text message
        uuid recruitment_request_id FK "nullable"
        uuid application_id FK "nullable"
        uuid interview_id FK "nullable"
        timestamptz read_at "nullable"
        timestamptz created_at
    }

    %% Candidate side
    users ||--o| candidate_profiles : "user_id"
    candidate_profiles ||--o{ candidate_documents : "candidate_id"
    candidate_profiles ||--o{ applications : "candidate_id"
    candidate_documents ||--o{ applications : "cv_document_id"
    applications |o--o{ candidate_documents : "application_id"

    %% Recruitment chain
    users ||--o{ recruitment_requests : "requested_by"
    users |o--o{ recruitment_requests : "reviewed_by"
    recruitment_requests ||--o{ job_postings : "recruitment_request_id"
    users ||--o{ job_postings : "created_by"
    users |o--o{ job_postings : "published_by / hr_decided_by / rubric_prepared_by"
    job_postings ||--o{ job_posting_versions : "posting_id"
    job_postings |o--|| job_posting_versions : "current_version_id"
    users ||--o{ job_posting_versions : "created_by / decided_by"
    job_posting_versions ||--o{ channel_plans : "posting_version_id"
    job_postings |o--|| channel_plans : "channel_plan_id (submitted)"
    users ||--o{ channel_plans : "created_by / decided_by"

    %% Application lifecycle
    job_postings ||--o{ applications : "job_posting_id"
    users |o--o{ applications : "manager_decision_by"
    users |o--o{ applications : "decided_by"
    applications ||--o{ screening_reviews : "application_id"
    users ||--o{ screening_reviews : "reviewer_id"
    applications ||--o{ interviews : "application_id"
    users ||--o{ interviews : "scheduled_by"
    interviews ||--o{ evaluations : "interview_id"
    users ||--o{ evaluations : "evaluator_id"
    users ||--o{ evaluations : "assigned_by"
    applications ||--|{ application_status_history : "application_id"
    users |o--o{ application_status_history : "changed_by"

    %% Notifications
    users ||--o{ notifications : "recipient_id"
    recruitment_requests |o--o{ notifications : "recruitment_request_id"
    applications |o--o{ notifications : "application_id"
    interviews |o--o{ notifications : "interview_id"
```

## 3. Constraints the diagram cannot show

| Constraint | Where |
|---|---|
| (`cv_document_id`, `candidate_id`) → `candidate_documents(id, candidate_id)` | applications – CV must belong to the applicant |
| (`application_id`, `candidate_id`) → `applications(id, candidate_id)` | candidate_documents – supporting document attached only to the uploader's own application |
| `decided_by IS NULL OR manager_decision IS NOT NULL` + agreement CHECKs | applications – HR Director and manager must both approve the final decision (spec step 9) |
| (`current_version_id`, `id`) → `job_posting_versions(id, posting_id)` | job_postings – the current version belongs to this posting |
| (`channel_plan_id`, `current_version_id`) → `channel_plans(id, posting_version_id)` | job_postings – the submitted plan belongs to the current version |
| (`base_version_id`, `posting_id`) → `job_posting_versions(id, posting_id)` | job_posting_versions – a version is based on a version of the same posting |
| UNIQUE(`job_posting_id`, `candidate_id`) | applications – no double application |
| UNIQUE(`interview_id`, `evaluator_id`) | evaluations – one evaluation per evaluator per interview |
| Partial UNIQUE "one active posting per request" | job_postings |
| `ready = (missing is empty)`, `decision = APPROVED ⇒ ready` | job_posting_versions – a version the AI says is incomplete cannot be approved |
| Versions immutable; AI captions immutable; decisions taken once | triggers `trg_job_posting_versions_guard`, `trg_channel_plans_guard` |
| `num_nonnulls(...) <= 1` | notifications – at most one context link |
| Status chain (request APPROVED → version + channel plan APPROVED by recruiter → HR_APPROVED → PUBLISHED, deadline in the future) | service layer + trigger `trg_job_postings_guard` |
