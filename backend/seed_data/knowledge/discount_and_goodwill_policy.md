# Discount & Goodwill Approval Policy

## Standard Discount Authority
- **Field Engineers:** Up to **10%** discount on paid jobs (parts + labour) without prior approval.
- **Service Managers:** Up to **25%** discount.
- **Any discount > 10%** requested by an engineer MUST be routed to the Service Manager for approval (`approvals` queue).

## Goodwill Policy
- Post-warranty **Goodwill** coverage (waiving part or labour cost within 30–60 days of expiry) always requires **Service Manager approval**.
- Engineers cannot promise free goodwill replacement on site without manager sign-off.

## Workflow When Approval Is Needed
1. JobSaathi creates a pending approval request assigned to the engineer's manager.
2. Once the engineer confirms the read-back summary, the job closes in status `closed_pending_approval` (stock is reserved/deducted).
3. As soon as the manager taps **Approve** or **Reject** on their dashboard/phone, the engineer's screen updates automatically and the final invoice/claim is released.

