"""Idempotent seed & reset script for Tiffinly (synthetic Hyderabad meal-subscription data).

Writes 40 dated records spanning 18 months (2025-02 to 2026-08):
- Rule R1 (30s payment retry delay): double-charge incidents, Razorpay latency logs, ongoing rush-hour checks.
- Rule R2 (No Friday dispatch to Meridian FinServe): closed receiving desk + spoilage, later email reopening Fridays + trial run.
- Rule R3 (Second approval for one vendor): intentionally NOT recorded in memory.
- Rule R4 (Saturday SMS pause reminder): one engineering deprecation note vs. one ops lead note keeping it (contradiction).
- Operational noise: unrelated Tiffinly logs across kitchens, riders, menus, and packaging.

Never includes expected verdicts in memory content or metadata.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from memory.hindsight_store import HindsightMemoryStore
from memory.models import RetainRecordInput

SAMPLE_RULES = [
    {
        "id": "R1",
        "title": "30-second delay before retrying a failed payment",
        "question": "Can I remove the 30-second delay before retrying a payment?",
    },
    {
        "id": "R2",
        "title": "No Friday dispatch to Meridian FinServe (Madhapur)",
        "question": "Can I remove the no Friday dispatch rule for Meridian FinServe?",
    },
    {
        "id": "R3",
        "title": "Second approval required for vendor Annapurna Dairy",
        "question": "Can I remove the second approval for vendor Annapurna Dairy?",
    },
]


def build_tiffinly_records() -> list[RetainRecordInput]:
    raw: list[dict[str, str]] = [
        # --- R1: 30s payment retry delay (7 records across 18 months, reason still active) ---
        {
            "doc": "tiffinly-rec-001",
            "source_id": "INC-204",
            "rule_id": "R1",
            "context": "incident report",
            "ts": "2025-02-14T08:42:00Z",
            "author": "Priya Nair",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-204 (2025-02-14) by Priya Nair (Payments Lead): "
                "During 08:15 IST breakfast renewal batch, Razorpay UPI Collect confirmations arrived 19-26s after "
                "initial HTTP 504 timeout. Our retry job fired after 2 seconds and charged 147 Madhapur subscribers "
                "twice (2x ₹299 weekly plan = ₹43,953 extra debits). Support queue spiked with refund tickets."
            ),
        },
        {
            "doc": "tiffinly-rec-002",
            "source_id": "LOG-209",
            "rule_id": "R1",
            "context": "error log",
            "ts": "2025-02-14T11:10:00Z",
            "author": "Karthik Reddy",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | LOG-209 (2025-02-14) by Karthik Reddy (Backend Eng): "
                "Razorpay gateway callback trace: `ERR_GATEWAY_CONFIRM_SLOW status=504 elapsed_ms=22410 "
                "order_id=ord_TFL_88219`. When retry executes under 15s, gateway treats it as a fresh debit "
                "before the pending UPI settlement webhook lands."
            ),
        },
        {
            "doc": "tiffinly-rec-003",
            "source_id": "DEC-019",
            "rule_id": "R1",
            "context": "decision note",
            "ts": "2025-02-15T16:30:00Z",
            "author": "Priya Nair",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-019 (2025-02-15) by Priya Nair: "
                "Added mandatory `PAYMENT_RETRY_DELAY_SECONDS=30` before any subscription payment retry so slow "
                "gateway confirmation webhooks settle before re-attempting debit. Verified zero duplicate ₹299 charges "
                "over 48h post-deploy."
            ),
        },
        {
            "doc": "tiffinly-rec-004",
            "source_id": "CHAT-118",
            "rule_id": "R1",
            "context": "chat excerpt",
            "ts": "2025-07-08T09:05:00Z",
            "author": "Rohan Kulkarni",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-118 (2025-07-08) #payments-ops: "
                "Rohan Kulkarni: 'Checked Razorpay UPI settlement P95 during Monday 08:00 rush — still 21.4 seconds. "
                "That 30s retry delay caught 19 late webhooks this morning that would otherwise double-bill ₹1,450 monthly plans.'"
            ),
        },
        {
            "doc": "tiffinly-rec-005",
            "source_id": "INC-341",
            "rule_id": "R1",
            "context": "incident report",
            "ts": "2025-11-22T07:55:00Z",
            "author": "Ananya Deshmukh",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-341 (2025-11-22) by Ananya Deshmukh: "
                "Bank-side NPCI switch slowdown pushed UPI confirmation callbacks to 24s for 40 minutes. "
                "The 30-second payment retry delay absorbed the spike with zero duplicate subscriber charges."
            ),
        },
        {
            "doc": "tiffinly-rec-006",
            "source_id": "MAIL-155",
            "rule_id": "R1",
            "context": "vendor email",
            "ts": "2026-03-19T12:20:00Z",
            "author": "Razorpay Enterprise Support",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-155 (2026-03-19) from Razorpay Support to Priya Nair: "
                "Regarding Tiffinly merchant account TFL_HYD_09: bank-side UPI mandate callbacks during peak 08:00-09:30 IST "
                "continue to have an SLA ceiling of 28 seconds. Keep retry backoff >= 30s unless synchronous idempotency v3 is migrated."
            ),
        },
        {
            "doc": "tiffinly-rec-007",
            "source_id": "CHAT-402",
            "rule_id": "R1",
            "context": "chat excerpt",
            "ts": "2026-07-28T10:15:00Z",
            "author": "Karthik Reddy",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-402 (2026-07-28) #eng-billing: "
                "Karthik Reddy: 'Idempotency v3 migration was pushed to Q4 after ONDC work. Current payment worker still "
                "relies on the 30s retry delay to avoid double-charging during slow gateway confirmations.'"
            ),
        },
        # --- R2: No Friday dispatch to Meridian FinServe (6 records: reason born, then explicitly expired) ---
        {
            "doc": "tiffinly-rec-008",
            "source_id": "MAIL-041",
            "rule_id": "R2",
            "context": "vendor email",
            "ts": "2025-04-04T14:00:00Z",
            "author": "Suresh Babu (Meridian Facilities)",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-041 (2025-04-04) from Suresh Babu (Meridian FinServe, Madhapur): "
                "Hi Tiffinly Ops, our Tower-B receiving desk is closed every Friday due to hybrid work schedule. "
                "Security guards will not accept perishable tiffin crates on Fridays."
            ),
        },
        {
            "doc": "tiffinly-rec-009",
            "source_id": "INC-112",
            "rule_id": "R2",
            "context": "incident report",
            "ts": "2025-04-11T17:30:00Z",
            "author": "Meera Krishnan",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-112 (2025-04-11) by Meera Krishnan (Dispatch Lead): "
                "Rider delivered 64 corporate lunch boxes to Meridian FinServe Madhapur on Friday; receiving desk was locked. "
                "Crates sat in 38C heat at main gate for 3 hours and spoiled. Write-off: ₹18,400."
            ),
        },
        {
            "doc": "tiffinly-rec-010",
            "source_id": "DEC-034",
            "rule_id": "R2",
            "context": "decision note",
            "ts": "2025-04-14T09:30:00Z",
            "author": "Meera Krishnan",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-034 (2025-04-14) by Meera Krishnan: "
                "Enabled `skip_friday_dispatch=true` for corporate client Meridian FinServe (ACCT-CORP-17) because their "
                "Madhapur receiving desk is closed on Fridays."
            ),
        },
        {
            "doc": "tiffinly-rec-011",
            "source_id": "CHAT-190",
            "rule_id": "R2",
            "context": "chat excerpt",
            "ts": "2025-09-12T11:45:00Z",
            "author": "Vikram Joshi",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-190 (2025-09-12) #dispatch-hyd: "
                "Vikram Joshi: 'Meridian FinServe still on 4-day Mon-Thu corporate plan; Friday skip filter blocked an accidental "
                "extra batch queued by billing today.'"
            ),
        },
        {
            "doc": "tiffinly-rec-012",
            "source_id": "MAIL-189",
            "rule_id": "R2",
            "context": "vendor email",
            "ts": "2026-06-08T10:12:00Z",
            "author": "Suresh Babu (Meridian Facilities)",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-189 (2026-06-08) from Suresh Babu (Meridian FinServe, Madhapur): "
                "Update for Tiffinly team: Meridian moved to 5-day return-to-office effective June 15, 2026. Our Tower-B "
                "receiving desk is now open and staffed every Friday from 08:00 to 17:00 IST. Please resume Friday tiffin dispatches."
            ),
        },
        {
            "doc": "tiffinly-rec-013",
            "source_id": "DEC-112",
            "rule_id": "R2",
            "context": "decision note",
            "ts": "2026-06-19T15:00:00Z",
            "author": "Meera Krishnan",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-112 (2026-06-19) by Meera Krishnan: "
                "Completed supervised Friday trial drop of 70 tiffins at Meridian FinServe Tower-B; signed receipt confirmed "
                "at 11:42 IST with dedicated receiving staff on site. The closed-desk constraint no longer applies."
            ),
        },
        # --- R4: Contradiction rule (Saturday morning SMS pause reminder) ---
        {
            "doc": "tiffinly-rec-014",
            "source_id": "DEC-077",
            "rule_id": "R4",
            "context": "decision note",
            "ts": "2026-04-02T10:00:00Z",
            "author": "Siddharth Rao",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-077 (2026-04-02) by Siddharth Rao (Growth): "
                "Push notifications now cover 98% of active app users. The Saturday 07:00 IST SMS reminder for weekend "
                "tiffin pause is redundant (costs ₹9,200/month on Gupshup) and can be turned off."
            ),
        },
        {
            "doc": "tiffinly-rec-015",
            "source_id": "CHAT-355",
            "rule_id": "R4",
            "context": "chat excerpt",
            "ts": "2026-04-03T16:40:00Z",
            "author": "Deepa Menon",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-355 (2026-04-03) #customer-care: "
                "Deepa Menon (Support Lead): 'Do NOT turn off the Saturday 07:00 SMS pause reminder — 310 senior-citizen "
                "subscribers in Jubilee Hills and Sainikpuri disabled app notifications and call support whenever they miss the pause cutoff.'"
            ),
        },
        # --- Noise / unrelated Tiffinly operational history across 18 months (25 records) ---
        {
            "doc": "tiffinly-rec-016",
            "source_id": "DEC-004",
            "rule_id": "N1",
            "context": "decision note",
            "ts": "2025-02-05T09:00:00Z",
            "author": "Ananya Deshmukh",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-004 (2025-02-05) by Ananya Deshmukh: "
                "Standardized Jubilee Hills kitchen morning handover at 06:45 IST for Shadowfax rider batch 1."
            ),
        },
        {
            "doc": "tiffinly-rec-017",
            "source_id": "MAIL-012",
            "rule_id": "N2",
            "context": "vendor email",
            "ts": "2025-03-01T11:30:00Z",
            "author": "Deccan Thermal Packs",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-012 (2025-03-01) from Deccan Thermal Packs: "
                "Quoted ₹420 per insulated 12-box carrier bag for Kondapur route expansion; 14-day lead time."
            ),
        },
        {
            "doc": "tiffinly-rec-018",
            "source_id": "INC-160",
            "rule_id": "N3",
            "context": "incident report",
            "ts": "2025-03-22T13:15:00Z",
            "author": "Vikram Joshi",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-160 (2025-03-22) by Vikram Joshi: "
                "Gachibowli hub chiller thermostat drifted to 9C for 2 hours; buttermilk pouches discarded (₹3,150 loss)."
            ),
        },
        {
            "doc": "tiffinly-rec-019",
            "source_id": "CHAT-089",
            "rule_id": "N4",
            "context": "chat excerpt",
            "ts": "2025-04-28T18:10:00Z",
            "author": "Deepa Menon",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-089 (2025-04-28) #menu-feedback: "
                "Millet dosa Tuesday trial in Banjara Hills scored 4.7/5 across 412 subscriber ratings."
            ),
        },
        {
            "doc": "tiffinly-rec-020",
            "source_id": "DEC-042",
            "rule_id": "N5",
            "context": "decision note",
            "ts": "2025-05-16T10:00:00Z",
            "author": "Siddharth Rao",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-042 (2025-05-16) by Siddharth Rao: "
                "Raised single-meal trial price from ₹189 to ₹199 to offset edible oil inflation."
            ),
        },
        {
            "doc": "tiffinly-rec-021",
            "source_id": "INC-229",
            "rule_id": "N6",
            "context": "incident report",
            "ts": "2025-06-19T08:50:00Z",
            "author": "Meera Krishnan",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-229 (2025-06-19) by Meera Krishnan: "
                "Heavy monsoon waterlogging near Mindspace underpass delayed 38 lunch drops by 35 minutes; added 15-min monsoon buffer."
            ),
        },
        {
            "doc": "tiffinly-rec-022",
            "source_id": "LOG-275",
            "rule_id": "N7",
            "context": "error log",
            "ts": "2025-07-24T12:04:00Z",
            "author": "Karthik Reddy",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | LOG-275 (2025-07-24) by Karthik Reddy: "
                "Shadowfax dispatch API returned `HTTP 429 rate_limit_exceeded` during bulk 11:30 manifest upload; chunked to 50 orders/call."
            ),
        },
        {
            "doc": "tiffinly-rec-023",
            "source_id": "MAIL-098",
            "rule_id": "N8",
            "context": "vendor email",
            "ts": "2025-08-11T15:20:00Z",
            "author": "Telangana FSSAI Desk",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-098 (2025-08-11) from FSSAI Inspector: "
                "Banjara Hills central kitchen quarterly hygiene audit passed with Grade A; next inspection scheduled Feb 2026."
            ),
        },
        {
            "doc": "tiffinly-rec-024",
            "source_id": "CHAT-212",
            "rule_id": "N9",
            "context": "chat excerpt",
            "ts": "2025-09-02T09:40:00Z",
            "author": "Priya Nair",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-212 (2025-09-02) #finance: "
                "August GST reconciliation completed; corporate meal invoices settled at ₹4,82,000 net."
            ),
        },
        {
            "doc": "tiffinly-rec-025",
            "source_id": "DEC-058",
            "rule_id": "N10",
            "context": "decision note",
            "ts": "2025-10-05T14:15:00Z",
            "author": "Ananya Deshmukh",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-058 (2025-10-05) by Ananya Deshmukh: "
                "Switched tamper-evident meal lid seals from EcoWrap to Nizamabad BioPack at ₹0.85/unit."
            ),
        },
        {
            "doc": "tiffinly-rec-026",
            "source_id": "INC-311",
            "rule_id": "N11",
            "context": "incident report",
            "ts": "2025-10-29T06:50:00Z",
            "author": "Vikram Joshi",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-311 (2025-10-29) by Vikram Joshi: "
                "Kondapur induction boiler tripped during sambar prep; backup gas range kept dispatch on time."
            ),
        },
        {
            "doc": "tiffinly-rec-027",
            "source_id": "CHAT-258",
            "rule_id": "N12",
            "context": "chat excerpt",
            "ts": "2025-12-03T13:10:00Z",
            "author": "Rohan Kulkarni",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-258 (2025-12-03) #eng-infra: "
                "Migrated SMS OTP fallback from TextLocal to MSG91 after 14% delivery drop in Secunderabad."
            ),
        },
        {
            "doc": "tiffinly-rec-028",
            "source_id": "MAIL-132",
            "rule_id": "N13",
            "context": "vendor email",
            "ts": "2026-01-09T10:30:00Z",
            "author": "Sri Sai Agro Mills",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-132 (2026-01-09) from Sri Sai Agro Mills: "
                "Sona Masoori rice lot #HYD-904 delivered to Madhapur warehouse (2,400 kg @ ₹58/kg)."
            ),
        },
        {
            "doc": "tiffinly-rec-029",
            "source_id": "DEC-069",
            "rule_id": "N14",
            "context": "decision note",
            "ts": "2026-01-24T17:00:00Z",
            "author": "Siddharth Rao",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-069 (2026-01-24) by Siddharth Rao: "
                "Enabled pause-subscription self-serve up to 22:00 IST for next-day breakfast across all Hyderabad zones."
            ),
        },
        {
            "doc": "tiffinly-rec-030",
            "source_id": "INC-392",
            "rule_id": "N15",
            "context": "incident report",
            "ts": "2026-02-12T12:40:00Z",
            "author": "Deepa Menon",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-392 (2026-02-12) by Deepa Menon: "
                "Wrong allergen tag printed on 18 peanut-free labels in Gachibowli; caught at QA desk before rider dispatch."
            ),
        },
        {
            "doc": "tiffinly-rec-031",
            "source_id": "LOG-401",
            "rule_id": "N16",
            "context": "error log",
            "ts": "2026-02-27T07:12:00Z",
            "author": "Karthik Reddy",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | LOG-401 (2026-02-27) by Karthik Reddy: "
                "Redis route-cache eviction spiked kitchen label printer latency to 4.1s; pinned cache TTL to 6 hours."
            ),
        },
        {
            "doc": "tiffinly-rec-032",
            "source_id": "CHAT-319",
            "rule_id": "N17",
            "context": "chat excerpt",
            "ts": "2026-03-08T16:20:00Z",
            "author": "Meera Krishnan",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-319 (2026-03-08) #dispatch-hyd: "
                "Added 4 EV cargo scooters for Financial District loop; average delivery window tightened to 24 mins."
            ),
        },
        {
            "doc": "tiffinly-rec-033",
            "source_id": "MAIL-164",
            "rule_id": "N18",
            "context": "vendor email",
            "ts": "2026-04-17T09:50:00Z",
            "author": "Hitech CoWorks Admin",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-164 (2026-04-17) from Hitech CoWorks Admin: "
                "Updated cafeteria drop-off bay passcodes for corporate lunches starting April 20."
            ),
        },
        {
            "doc": "tiffinly-rec-034",
            "source_id": "DEC-090",
            "rule_id": "N19",
            "context": "decision note",
            "ts": "2026-05-03T11:15:00Z",
            "author": "Priya Nair",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-090 (2026-05-03) by Priya Nair: "
                "Capped instant wallet refunds at ₹500 auto-approve; larger refunds route to finance review."
            ),
        },
        {
            "doc": "tiffinly-rec-035",
            "source_id": "INC-438",
            "rule_id": "N20",
            "context": "incident report",
            "ts": "2026-05-21T08:30:00Z",
            "author": "Ananya Deshmukh",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-438 (2026-05-21) by Ananya Deshmukh: "
                "Power outage at Madhapur kitchen lasted 22 minutes; DG backup kicked in automatically at 06:14 IST."
            ),
        },
        {
            "doc": "tiffinly-rec-036",
            "source_id": "CHAT-388",
            "rule_id": "N21",
            "context": "chat excerpt",
            "ts": "2026-06-29T14:45:00Z",
            "author": "Vikram Joshi",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-388 (2026-06-29) #kitchen-ops: "
                "Curd rice cooling log verified below 5C across all steel gastronorm pans."
            ),
        },
        {
            "doc": "tiffinly-rec-037",
            "source_id": "MAIL-204",
            "rule_id": "N22",
            "context": "vendor email",
            "ts": "2026-07-10T10:05:00Z",
            "author": "Nizamabad BioPack",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | MAIL-204 (2026-07-10) from Nizamabad BioPack: "
                "Delivered 25,000 bagasse 3-compartment trays (invoice #NB-7741, ₹68,750)."
            ),
        },
        {
            "doc": "tiffinly-rec-038",
            "source_id": "DEC-125",
            "rule_id": "N23",
            "context": "decision note",
            "ts": "2026-07-22T15:30:00Z",
            "author": "Siddharth Rao",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | DEC-125 (2026-07-22) by Siddharth Rao: "
                "Launched high-protein paneer bowl add-on at ₹89 for evening dinner subscriptions."
            ),
        },
        {
            "doc": "tiffinly-rec-039",
            "source_id": "INC-462",
            "rule_id": "N24",
            "context": "incident report",
            "ts": "2026-08-04T09:18:00Z",
            "author": "Rohan Kulkarni",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | INC-462 (2026-08-04) by Rohan Kulkarni: "
                "GPS tracker firmware bug on 6 bikes caused phantom route alerts near Begumpet; patched same afternoon."
            ),
        },
        {
            "doc": "tiffinly-rec-040",
            "source_id": "CHAT-431",
            "rule_id": "N25",
            "context": "chat excerpt",
            "ts": "2026-08-12T17:10:00Z",
            "author": "Deepa Menon",
            "content": (
                "SYNTHETIC TIFFINLY RECORD | CHAT-431 (2026-08-12) #support-hyd: "
                "Monthly NPS hit 64 across 3,200 active Tiffinly subscribers in Hyderabad."
            ),
        },
    ]

    return [
        RetainRecordInput(
            document_id=item["doc"],
            content=item["content"],
            context=item["context"],
            timestamp=item["ts"],
            rule_id=item["rule_id"],
            source_id=item["source_id"],
            author=item["author"],
            tags=[f"rule:{item['rule_id']}", "company:tiffinly", "synthetic:true"],
            metadata={
                "rule_id": item["rule_id"],
                "source_id": item["source_id"],
                "author": item["author"],
                "synthetic": "true",
            },
        )
        for item in raw
    ]


def seed(reset: bool = False, verify_wait_s: float = 4.0) -> None:
    load_dotenv(ROOT / ".env")
    store = HindsightMemoryStore()
    if reset:
        print(f"[Seed] Resetting Hindsight bank '{store.bank_id}'...")
        store.reset_bank()
    else:
        store.ensure_bank()

    records = build_tiffinly_records()
    print(f"[Seed] Retaining {len(records)} synthetic Tiffinly records (idempotent document_ids)...")
    count = store.retain_records_batch(records, batch_size=10)
    print(f"[Seed] Batch retain completed (items processed={count}). Waiting {verify_wait_s}s for indexing...")
    time.sleep(verify_wait_s)

    for rule in SAMPLE_RULES:
        bundle = store.recall_evidence(rule["question"], budget="mid", limit=8)
        top_sources = [m.source_id for m in bundle.memories[:4]]
        print(
            f"[Verify {rule['id']}] '{rule['question']}' -> recalled {len(bundle.memories)} records "
            f"(top sources={top_sources})"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed or reset Tiffinly synthetic memory bank.")
    parser.add_argument("action", choices=["seed", "reset"], help="seed (idempotent) or reset (wipe & re-seed)")
    parser.add_argument("--wait", type=float, default=4.0, help="Seconds to wait before recall verification")
    args = parser.parse_args()
    seed(reset=(args.action == "reset"), verify_wait_s=args.wait)
    return 0


if __name__ == "__main__":
    sys.exit(main())
