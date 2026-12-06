"""Curated multi-document enterprise packets with realistic SOPs, MSAs, DPAs, and Runbooks."""

from __future__ import annotations

from typing import List
from backend.app.models import DocumentItem, DocumentPacket


def get_seed_packets() -> List[DocumentPacket]:
    return [
        DocumentPacket(
            packet_id="pkt-finops-msa-01",
            title="Meridian Cloud Core Banking — MSA, DPA & DR Runbook Packet",
            domain="Financial Services & Regulated Cloud",
            description=(
                "28-page enterprise contract & operational packet covering Master Services Agreement, "
                "Data Processing Addendum, and Tier-1 Disaster Recovery Runbook with 3 cross-document conflicts."
            ),
            total_pages=28,
            created_at="2026-11-18T14:20:00Z",
            documents=[
                DocumentItem(
                    doc_id="doc-meridian-msa-v4",
                    title="Meridian Vendor Master Services Agreement (MSA v4.2)",
                    doc_type="MSA",
                    version="4.2",
                    effective_date="2026-01-01",
                    page_count=12,
                    content=(
                        "SECTION 4.2 SECURITY INCIDENT REPORTING: Vendor shall notify Client Security Operations "
                        "within 72 hours of confirming any unauthorized disclosure of Confidential Information.\n\n"
                        "SECTION 6.1 SERVICE AVAILABILITY & RECOVERY: For Production Core Ledger workloads, "
                        "Vendor guarantees a Recovery Time Objective (RTO) of 4 hours and a Recovery Point Objective (RPO) of 15 minutes.\n\n"
                        "SECTION 8.4 DATA RETENTION & PURGE: Upon termination of this Agreement, Vendor shall retain "
                        "immutable transaction audit logs for 7 years to satisfy SEC Rule 17a-4 obligations.\n\n"
                        "SECTION 9.2 ENCRYPTION STANDARDS: All customer data at rest must be encrypted with AES-256-GCM "
                        "and customer-managed KMS keys must be rotated every 90 days.\n\n"
                        "SECTION 11.1 API RATE QUOTA: Standard enterprise tenants are provisioned with an API burst quota of 2500 requests per minute."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-meridian-dpa-v3",
                    title="Meridian Data Processing Addendum (DPA v3.1)",
                    doc_type="DPA",
                    version="3.1",
                    effective_date="2026-03-10",
                    page_count=8,
                    content=(
                        "ARTICLE 3.1 BREACH NOTIFICATION SLA: Processor shall notify Controller without undue delay "
                        "and in no event later than 24 hours after becoming aware of a Personal Data Breach affecting regulated accounts.\n\n"
                        "ARTICLE 5.3 SUB-PROCESSOR GOVERNANCE: Processor must provide 30 days advance written notice "
                        "prior to authorizing any new sub-processor handling EU or US financial records.\n\n"
                        "ARTICLE 7.2 CRYPTOGRAPHIC KEY ROTATION: Encryption keys safeguarding PII vaults must undergo "
                        "automated cryptographic rotation every 90 days with HSM attestation."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-meridian-dr-runbook",
                    title="Tier-1 Core Ledger Disaster Recovery Runbook (SOP-DR-19)",
                    doc_type="Runbook",
                    version="2.6",
                    effective_date="2026-04-02",
                    page_count=8,
                    content=(
                        "RUNBOOK STEP 1.2 FAILOVER TARGETS: On-call SREs must complete active-passive regional failover "
                        "within a strict Recovery Time Objective (RTO) of 15 minutes and Recovery Point Objective (RPO) of 5 minutes.\n\n"
                        "RUNBOOK STEP 4.4 LOG LIFECYCLE CLEANUP: Automated S3 lifecycle policies purge all transaction "
                        "audit logs after 90 days to control cold-tier storage spend.\n\n"
                        "RUNBOOK STEP 6.1 THROTTLE SAFEGUARD: Edge gateway enforces an API burst quota of 2500 requests per minute per tenant."
                    ),
                ),
            ],
        ),
        DocumentPacket(
            packet_id="pkt-hipaa-ai-02",
            title="Vanguard Health AI Triage — HIPAA BAA, Clinical SOP & Infra Policy",
            domain="Healthcare & Life Sciences",
            description=(
                "24-page healthcare AI governance packet spanning Business Associate Agreement, "
                "Clinical Triage SOP, and AWS Bedrock Guardrail Policy."
            ),
            total_pages=24,
            created_at="2026-11-22T09:15:00Z",
            documents=[
                DocumentItem(
                    doc_id="doc-vanguard-baa-v2",
                    title="HIPAA Business Associate Agreement (BAA v2.0)",
                    doc_type="MSA",
                    version="2.0",
                    effective_date="2026-02-01",
                    page_count=10,
                    content=(
                        "CLAUSE 2.4 BREACH REPORTING: Business Associate shall report any Security Incident involving "
                        "unsecured ePHI within 48 hours of discovery.\n\n"
                        "CLAUSE 4.1 PHI RETENTION SCHEDULE: Clinical decision audit trails containing ePHI must be retained "
                        "for 6 years from the date of creation in compliance with 45 CFR 164.530(j).\n\n"
                        "CLAUSE 6.3 ZERO DATA RETENTION INFERENCE: Third-party LLM endpoints must operate with zero prompt retention "
                        "and customer keys rotated every 30 days."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-vanguard-sop-clin",
                    title="Clinical AI Triage Operating Procedure (SOP-CL-08)",
                    doc_type="SOP",
                    version="1.9",
                    effective_date="2026-05-01",
                    page_count=8,
                    content=(
                        "PROCEDURE 3.2 INCIDENT ESCALATION: Any suspected ePHI leakage from AI triage summaries must be "
                        "escalated to the Privacy Officer within 12 hours of initial alert detection.\n\n"
                        "PROCEDURE 5.1 HUMAN REVIEW GATE: All high-acuity diagnostic recommendations require licensed clinician "
                        "sign-off within 15 minutes before EHR write-back.\n\n"
                        "PROCEDURE 7.4 MODEL AUDIT STORAGE: Triage prompt logs are purged from hot storage after 30 days."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-vanguard-infra-pol",
                    title="Bedrock & Anthropic Inference Security Policy (POL-AI-04)",
                    doc_type="Policy",
                    version="3.0",
                    effective_date="2026-05-12",
                    page_count=6,
                    content=(
                        "POLICY 2.1 KEY MANAGEMENT: KMS encryption keys protecting inference logs and vector indices "
                        "shall be rotated every 365 days using AWS managed rotation.\n\n"
                        "POLICY 4.2 RECOVERY OBJECTIVE: Clinical inference endpoints maintain a Recovery Time Objective (RTO) of 30 minutes."
                    ),
                ),
            ],
        ),
        DocumentPacket(
            packet_id="pkt-supply-sla-03",
            title="Apex Global Logistics — Enterprise Carrier SLA & Warehouse SOP",
            domain="Supply Chain & Industrial Operations",
            description=(
                "32-page logistics operations packet reconciling enterprise carrier SLA penalties, "
                "API throughput commitments, and automated warehouse failover procedures."
            ),
            total_pages=32,
            created_at="2026-11-26T16:40:00Z",
            documents=[
                DocumentItem(
                    doc_id="doc-apex-sla-2026",
                    title="Apex Enterprise Carrier SLA Schedule (SLA-2026-A)",
                    doc_type="SLA",
                    version="5.0",
                    effective_date="2026-01-15",
                    page_count=14,
                    content=(
                        "SLA 1.1 PLATFORM AVAILABILITY: Tracking APIs maintain 99.95% monthly uptime with a "
                        "Recovery Time Objective (RTO) of 1 hour for regional dispatch outages.\n\n"
                        "SLA 2.3 API RATE LIMITING: Enterprise EDI partners are guaranteed an API burst quota of 5000 requests per minute.\n\n"
                        "SLA 4.2 INCIDENT NOTIFICATION: Carrier shall notify Enterprise Ops of P1 security incidents within 4 hours."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-apex-wh-runbook",
                    title="Automated Fulfillment Gateway Runbook (RB-WH-41)",
                    doc_type="Runbook",
                    version="3.4",
                    effective_date="2026-06-01",
                    page_count=10,
                    content=(
                        "STEP 2.1 EDGE THROTTLING: WAF rate-limit rule caps all external EDI partners at an API burst quota of 1200 requests per minute "
                        "to prevent inventory database contention.\n\n"
                        "STEP 3.5 DR RECOVERY WINDOW: Regional database rebuild from cross-region snapshots completes within a Recovery Time Objective (RTO) of 6 hours.\n\n"
                        "STEP 5.2 AUDIT LOG ARCHIVAL: Dispatch event logs are retained for 3 years in Glacier Deep Archive."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-apex-sec-sop",
                    title="Enterprise Cyber Defense & Breach SOP (SOP-SEC-12)",
                    doc_type="SOP",
                    version="2.2",
                    effective_date="2026-06-15",
                    page_count=8,
                    content=(
                        "SECTION 2.1 BREACH SLA: Security Operations notifies enterprise partners of confirmed P1 security incidents within 4 hours.\n\n"
                        "SECTION 3.3 KEY ROTATION: Mutual TLS signing certificates and KMS encryption keys are rotated every 90 days.\n\n"
                        "SECTION 4.1 LOG RETENTION: Security audit logs must be retained for 5 years for ISO 27001 certification."
                    ),
                ),
            ],
        ),
        DocumentPacket(
            packet_id="pkt-gov-fedramp-04",
            title="Federal Advisory Cloud — FedRAMP High SSP, Incident SOP & Vendor MSA",
            domain="Public Sector & Defense Advisory",
            description=(
                "36-page FedRAMP High compliance packet aligning System Security Plan controls, "
                "US-CERT incident reporting SOPs, and contractor MSA clauses."
            ),
            total_pages=36,
            created_at="2026-12-01T11:05:00Z",
            documents=[
                DocumentItem(
                    doc_id="doc-fed-ssp-high",
                    title="FedRAMP High System Security Plan Excerpt (SSP-FH-09)",
                    doc_type="Policy",
                    version="4.1",
                    effective_date="2026-04-01",
                    page_count=16,
                    content=(
                        "CONTROL IR-6 INCIDENT REPORTING: Confirmed cyber incidents affecting federal workloads must be reported "
                        "to US-CERT and the Authorizing Official within 1 hour of detection.\n\n"
                        "CONTROL AU-11 AUDIT RETENTION: Immutable security audit logs shall be retained for 7 years "
                        "in FIPS 140-3 validated storage.\n\n"
                        "CONTROL SC-12 CRYPTOGRAPHIC KEYS: FIPS-validated KMS keys must be rotated every 90 days."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-fed-msa-contractor",
                    title="Subcontractor Cloud Services MSA (MSA-GOV-14)",
                    doc_type="MSA",
                    version="2.8",
                    effective_date="2026-02-20",
                    page_count=12,
                    content=(
                        "ARTICLE 8.1 SECURITY NOTICE: Subcontractor shall provide written notification of any cyber incident "
                        "within 48 hours of internal confirmation.\n\n"
                        "ARTICLE 10.2 DISASTER RECOVERY: Subcontractor commits to a Recovery Time Objective (RTO) of 2 hours "
                        "and Recovery Point Objective (RPO) of 15 minutes.\n\n"
                        "ARTICLE 12.4 KEY MANAGEMENT: Subcontractor rotates storage encryption keys every 180 days."
                    ),
                ),
                DocumentItem(
                    doc_id="doc-fed-ops-runbook",
                    title="GovCloud SRE Recovery & Audit Runbook (RB-GOV-03)",
                    doc_type="Runbook",
                    version="1.7",
                    effective_date="2026-05-18",
                    page_count=8,
                    content=(
                        "PROCEDURE 1.4 FAILOVER SLA: Automated GovCloud multi-AZ failover restores API availability "
                        "within a Recovery Time Objective (RTO) of 2 hours.\n\n"
                        "PROCEDURE 3.1 AUDIT LOGGING: CloudTrail and MCP workflow audit logs are locked with Object Lock "
                        "and retained for 7 years."
                    ),
                ),
            ],
        ),
    ]
