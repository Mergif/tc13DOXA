# DOXA – Entity-Relationship Diagram

> Status: **IMPLEMENTED on 2026-12-21** – migrations `d3e5f7a9b1c2`, `e4f6a8b0c2d4`, `f7a9b1c3d5e6` applied to Neon (head `f7a9b1c3d5e6`). Matches [database-schema.md](database-schema.md) exactly.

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
    recruitment_requests ||--o{ job_profiles : "versions"
    job_profiles ||--o{ recruitment_strategies : "versions"
    job_profiles ||--o{ job_postings : "published as"
    recruitment_strategies ||--o{ job_postings : "follows (composite FK)"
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

    job_profiles {
        uuid id PK
        uuid recruitment_request_id FK
        smallint version "UK with request"
        varchar title
        text description
        jsonb required_skills
        smallint min_years_experience
        educationlevel required_education_level
        jobprofilestatus status
        uuid created_by FK
        timestamptz submitted_at "nullable"
        uuid validated_by FK "nullable"
        timestamptz validated_at "nullable"
        text review_comment "nullable"
        jsonb evaluation_rubric "nullable, by manager"
        uuid rubric_prepared_by FK "nullable"
        timestamptz rubric_prepared_at "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    recruitment_strategies {
        uuid id PK
        uuid job_profile_id FK
        smallint version "UK with profile"
        jsonb sourcing_channels
        jsonb search_criteria
        text notes "nullable"
        recruitmentstrategystatus status
        uuid created_by FK
        timestamptz submitted_at "nullable"
        uuid reviewed_by FK "nullable"
        timestamptz reviewed_at "nullable"
        text review_comment "nullable"
        timestamptz created_at
        timestamptz updated_at
    }

    job_postings {
        uuid id PK
        uuid job_profile_id FK
        uuid recruitment_strategy_id FK "composite with job_profile_id"
        varchar title
        text public_description
        jsonb required_document_types
        jobpostingstatus status
        timestamptz application_deadline
        timestamptz published_at "nullable"
        uuid published_by FK "nullable"
        timestamptz closed_at "nullable"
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
    recruitment_requests ||--o{ job_profiles : "recruitment_request_id"
    users ||--o{ job_profiles : "created_by"
    users |o--o{ job_profiles : "validated_by"
    users |o--o{ job_profiles : "rubric_prepared_by"
    job_profiles ||--o{ recruitment_strategies : "job_profile_id"
    users ||--o{ recruitment_strategies : "created_by"
    users |o--o{ recruitment_strategies : "reviewed_by"
    job_profiles ||--o{ job_postings : "job_profile_id"
    recruitment_strategies ||--o{ job_postings : "recruitment_strategy_id"
    users ||--o{ job_postings : "created_by"
    users |o--o{ job_postings : "published_by"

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
| (`recruitment_strategy_id`, `job_profile_id`) → `recruitment_strategies(id, job_profile_id)` | job_postings – strategy must belong to the same profile |
| UNIQUE(`job_posting_id`, `candidate_id`) | applications – no double application |
| UNIQUE(`interview_id`, `evaluator_id`) | evaluations – one evaluation per evaluator per interview |
| Partial UNIQUE "one VALIDATED profile per request", "one APPROVED strategy per profile" | job_profiles, recruitment_strategies |
| `num_nonnulls(...) <= 1` | notifications – at most one context link |
| Status chain (request APPROVED → profile VALIDATED → strategy APPROVED → posting PUBLISHED) | service layer + triggers, see design decision D12 |
