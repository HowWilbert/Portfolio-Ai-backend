# Portfolio AI
## Product Requirements Document (PRD)

**Document Version:** 0.1  
**Status:** Draft  
**Product Category:** AI-powered Professional Profile and Candidate Evaluation Platform

---

## 1. Product Overview

Portfolio AI is an AI-powered professional profile platform that enables recruiters and HR professionals to interact with a candidate's verified professional information through a conversational interface.

The platform maintains a structured knowledge base containing a candidate's academic background, technical skills, projects, professional experience, achievements and certifications.

Using Large Language Models (LLMs) and Retrieval-Augmented Generation (RAG), the platform answers recruiter queries using information retrieved from this knowledge base.

Recruiters can also upload Job Descriptions (JDs) to receive an evidence-based assessment of how closely a candidate's profile aligns with the role requirements.

## 2. Problem Statement

Traditional portfolios and resumes present candidate information in static formats.

Recruiters often need to:
- Navigate multiple documents to understand a candidate.
- Manually identify relevant technical skills.
- Understand the candidate's actual contributions to projects.
- Compare candidate experience against job requirements.
- Identify gaps between candidate capabilities and role expectations.

Portfolio AI aims to simplify this process through an interactive, evidence-based conversational experience.

## 3. Product Objectives

1. Create a centralized and structured professional knowledge base.
2. Allow recruiters to interact with candidate information conversationally.
3. Provide accurate answers grounded in verified candidate information.
4. Enable Job Description analysis and candidate-role alignment assessment.
5. Identify strengths, gaps and missing evidence.
6. Provide transparent references supporting AI-generated responses.

## 4. Target Users

### Primary User: HR Professionals and Recruiters

Recruiters use the platform to:
- Explore candidate backgrounds.
- Ask technical and professional questions.
- Upload job descriptions.
- Evaluate candidate-role alignment.
- Understand strengths and skill gaps.

### Secondary User: Candidate / Platform Administrator

The candidate manages the professional knowledge base by:
- Updating personal information.
- Adding projects and experience.
- Uploading documents.
- Managing skills and achievements.
- Reviewing and maintaining knowledge accuracy.

## 5. Core Functional Requirements

### FR-01: Professional Knowledge Management
The administrator shall be able to add, update and manage professional information.

### FR-02: Document Ingestion
The platform shall support uploading supported document formats, initially PDF and DOCX.

### FR-03: Knowledge Processing
The system shall extract text, generate meaningful chunks and create embeddings for semantic retrieval.

### FR-04: Conversational Interface
Recruiters shall be able to ask questions about the candidate through a chat interface.

### FR-05: Evidence-Based Responses
The system shall generate answers using retrieved candidate information and provide supporting references wherever available.

### FR-06: Job Description Analysis
Recruiters shall be able to upload a job description for requirement extraction and candidate-profile evaluation.

### FR-07: Candidate Fit Assessment
The system shall provide a weighted evidence-based match assessment, highlighting strengths, partial matches and missing requirements.

### FR-08: Knowledge Updates
The administrator shall be able to update or remove outdated professional information.

## 6. Non-Functional Requirements

- Accuracy: Avoid unsupported claims about candidate qualifications.
- Security: Protect administrator operations and sensitive information.
- Scalability: Support increasing knowledge volume and concurrent users.
- Maintainability: Use modular and configurable backend components.
- Performance: Minimize retrieval and response latency.
- Reliability: Handle failures from external AI providers gracefully.
- Observability: Maintain logs and metrics for troubleshooting and evaluation.

## 7. AI Behaviour and Guardrails

- Candidate information must be grounded in the approved knowledge base.
- Academic, personal and professional experience must be distinguished.
- The system must not fabricate skills, achievements or work experience.
- Missing information must be explicitly acknowledged.
- Job-fit scores must be calculated using a defined scoring methodology.
- Uploaded documents must be treated as untrusted input.
- The platform must not represent its match score as a hiring probability.

## 8. Initial Technology Direction

| Component | Proposed Technology |
|---|---|
| Frontend | Next.js |
| Backend | Python + FastAPI |
| Database | PostgreSQL |
| Vector Search | pgvector |
| ORM | SQLAlchemy |
| AI Architecture | RAG |
| Document Processing | PyMuPDF, python-docx |
| Deployment | Vercel + Render |

## 9. Initial Product Scope

**MVP includes:**
- Single candidate profile.
- Structured professional knowledge base.
- PDF and DOCX ingestion.
- Vector-based knowledge retrieval.
- Conversational AI interface.
- Evidence-backed responses.
- Job Description analysis.
- Basic administrator dashboard.

**Out of scope for MVP:**
- Multi-candidate recruitment management.
- ATS integrations.
- Automated hiring decisions.
- Candidate ranking across multiple applicants.
- Enterprise subscription and billing management.

## 10. Success Metrics

Initial metrics to evaluate product quality:

- Percentage of questions answered correctly.
- Retrieval precision and recall.
- Unsupported-claim rate.
- JD requirement extraction accuracy.
- Job-fit assessment consistency.
- Average response latency.
- Successful document ingestion rate.

---

**Document Owner:** Product Development  
**Version History:** v0.1 — Initial product definition