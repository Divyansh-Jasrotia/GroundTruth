"""The stub scenario.

Deterministic fixture data shaped to exercise the product's actual claim, not to look good.
It encodes the spec section 9 video beat (1:50-2:40) directly:

    "Two clusters look equally hot; one has three funded works and a persistent problem.
     Show the ranking change and the flag."

Kasba Peth and Yerwada are built as near-identical twins - same category, near-identical
population, deprivation, severity and persistence. The ONLY meaningful difference is that
Kasba Peth has three sanctioned works whose problem persists and which are not visible in
imagery. If the ranking cannot separate them correctly, the product does not work, and the
S8 property tests will say so.

Kothrud exists to exercise the honesty guard: its prior work is a DRAIN, which is not
visually verifiable (spec section 11), so the system must return UNKNOWN rather than a
verdict it cannot support.

THIS IS SAMPLE DATA. Every record carries is_sample_data=True (spec section 11).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from groundtruth.contracts import (
    Channel,
    DeliveryEvidence,
    DeliveryStatus,
    DemandCategory,
    DemandCluster,
    DemandRecord,
    EvidenceType,
    LocationRef,
    SanctionedWork,
    hash_citizen_ref,
)

SALT = "stub-scenario-salt"
BASE = datetime(2026, 8, 1, 9, 0, 0)

# (ward, category, population, deprivation, mean_severity, distinct_months, demand_count)
WARDS = [
    ("Kasba Peth",   DemandCategory.DRAINAGE,        42_000, 0.62, 4.4, 7, 214),
    ("Yerwada",      DemandCategory.DRAINAGE,        41_000, 0.60, 4.3, 7, 203),
    ("Hadapsar",     DemandCategory.WATER_SUPPLY,    55_000, 0.55, 4.0, 5, 178),
    ("Aundh",        DemandCategory.ROAD,            38_000, 0.30, 3.5, 4,  96),
    ("Shivajinagar", DemandCategory.SANITATION,      28_000, 0.45, 3.2, 3,  71),
    ("Kothrud",      DemandCategory.STREET_LIGHTING, 33_000, 0.25, 2.8, 2,  44),
]

# Real multilingual phrasings, so S4's golden set has something to be compared against and
# the demo shows genuine script rendering rather than transliteration.
SAMPLE_TEXTS: dict[DemandCategory, list[tuple[str, str, str]]] = {
    # (language, source text, English gloss)
    DemandCategory.DRAINAGE: [
        ("mr", "आमच्या रस्त्यावर गटार नाही, दर पावसाळ्यात पाणी साचते",
         "no drainage on our street, floods every monsoon"),
        ("hi", "बारिश में पूरा मोहल्ला डूब जाता है, नाली बनवाइए",
         "the whole neighbourhood floods in the rain, please build a drain"),
    ],
    DemandCategory.WATER_SUPPLY: [
        ("mr", "तीन दिवसांपासून नळाला पाणी आलेले नाही",
         "no tap water for three days"),
        ("hi", "पानी हफ्ते में सिर्फ दो बार आता है", "water comes only twice a week"),
    ],
    DemandCategory.ROAD: [
        ("en", "the road near the school has huge potholes, unsafe for children",
         "the road near the school has huge potholes, unsafe for children"),
        ("mr", "रस्त्यावर मोठे खड्डे आहेत, अपघात होतात", "big potholes on the road, accidents happen"),
    ],
    DemandCategory.SANITATION: [
        ("hi", "कूड़ा हफ्तों से नहीं उठाया गया", "garbage has not been collected for weeks"),
        ("mr", "सार्वजनिक शौचालय बंद आहे", "the public toilet is closed"),
    ],
    DemandCategory.STREET_LIGHTING: [
        ("mr", "रस्त्यावरचे दिवे महिनाभर बंद आहेत", "street lights have been off for a month"),
        ("hi", "अंधेरे में चलना असुरक्षित है", "unsafe to walk in the dark"),
    ],
}


def _loc(ward: str, lat: float, lon: float, uncertain: bool = False) -> LocationRef:
    return LocationRef(
        state="Maharashtra",
        district="Pune",
        ward=ward,
        lat=lat,
        lon=lon,
        geo_confidence=0.45 if uncertain else 0.92,
        location_uncertain=uncertain,
    )


def _ward_coords(i: int) -> tuple[float, float]:
    """Deterministic points scattered around Pune. Fixture geometry, not real surveying."""
    return (18.52 + 0.012 * i, 73.85 + 0.010 * i)


def build_records() -> list[DemandRecord]:
    """A small representative sample per ward. Volume lives in `demand_count` on the cluster.

    Generating 200+ full records per ward would make the stub slow for no benefit - the
    Spine only needs enough records to populate the why-panel's evidence excerpts.
    """
    records: list[DemandRecord] = []
    for i, (ward, category, _pop, _dep, severity, months, _count) in enumerate(WARDS):
        lat, lon = _ward_coords(i)
        texts = SAMPLE_TEXTS.get(category, SAMPLE_TEXTS[DemandCategory.DRAINAGE])
        for j in range(4):
            lang, src, gloss = texts[j % len(texts)]
            records.append(
                DemandRecord(
                    record_id=f"stub-rec-{i:02d}-{j:02d}",
                    received_at=BASE - timedelta(days=j * 17 + i),
                    channel=Channel.WHATSAPP if j % 2 == 0 else Channel.WEB,
                    evidence_type=EvidenceType.VOICE if j == 0 else EvidenceType.TEXT,
                    source_language=lang,
                    citizen_ref=hash_citizen_ref(f"stub-citizen-{i}-{j}", SALT),
                    raw_text=src,
                    text_normalised_en=gloss,
                    category=category,
                    severity=max(1, min(5, round(severity))),
                    location=_loc(ward, lat, lon),
                    extraction_confidence=0.0,  # stub does no extraction
                    extraction_model=None,
                    is_sample_data=True,
                )
            )
    return records


def build_clusters(records: list[DemandRecord]) -> list[DemandCluster]:
    clusters: list[DemandCluster] = []
    for i, (ward, category, pop, dep, severity, months, count) in enumerate(WARDS):
        lat, lon = _ward_coords(i)
        member_ids = [r.record_id for r in records if r.location.ward == ward]
        clusters.append(
            DemandCluster(
                cluster_id=f"stub-cl-{i:02d}",
                location=_loc(ward, lat, lon),
                category=category,
                record_ids=member_ids,
                demand_count=count,
                mean_severity=severity,
                distinct_months=months,
                population_served=pop,
                deprivation_index=dep,
                is_sample_data=True,
            )
        )
    return clusters


# (work_id, ward_index, name, class, amount, sanction date, portal-claimed status)
WORKS = [
    ("MP-PUN-2023-0412", 0, "Construction of RCC storm water drain and approach road at Ward 12, Kasba Peth",
     "road", 4_800_000.0, date(2023, 6, 14), "Completed"),
    ("MP-PUN-2022-0188", 0, "Widening and strengthening of internal road at Ward 12, Kasba Peth",
     "road", 3_200_000.0, date(2022, 9, 2), "Completed"),
    ("MP-PUN-2024-0031", 0, "Construction of community hall and paved area at Ward 12, Kasba Peth",
     "building", 6_500_000.0, date(2024, 1, 20), "Completed"),
    ("MP-PUN-2023-0501", 3, "Resurfacing of arterial road at Ward 08, Aundh",
     "road", 5_100_000.0, date(2023, 3, 11), "Completed"),
    ("MP-PUN-2023-0655", 2, "Laying of water supply pipeline at Ward 21, Hadapsar",
     "pipeline", 7_400_000.0, date(2023, 8, 5), "Completed"),
    ("MP-PUN-2024-0102", 5, "Construction of covered drain at Ward 17, Kothrud",
     "drain", 1_900_000.0, date(2024, 2, 28), "Completed"),
    # Kothrud's demand is STREET LIGHTING, and this is the sanction that could actually have
    # answered it. Without it the ward's only prior work was a drain, which answers a
    # different need entirely - so once the delivery verdict was correctly narrowed to
    # category-relevant works, Kothrud had no relevant sanction at all and stopped
    # demonstrating the honesty guard it exists to demonstrate. Street lights are themselves
    # an unverifiable class, so the withheld verdict still lands, and the drain still sits in
    # the why-panel as ward context.
    ("MP-PUN-2023-0777", 5, "Providing and fixing of high mast street light at Ward 17, Kothrud",
     "street_light", 1_100_000.0, date(2023, 11, 9), "Completed"),
]


def build_works() -> list[SanctionedWork]:
    works: list[SanctionedWork] = []
    for work_id, ward_idx, name, work_class, amount, sanction_date, status in WORKS:
        ward = WARDS[ward_idx][0]
        lat, lon = _ward_coords(ward_idx)
        works.append(
            SanctionedWork(
                work_id=work_id,
                work_name_raw=name,
                district="Pune",
                implementing_agency="Pune Municipal Corporation",
                sanctioned_amount_inr=amount,
                sanction_date=sanction_date,
                reported_status=status,
                work_class=work_class,
                # Ungeocoded until S5 runs. MPLADS ships no coordinates.
                location=LocationRef(state="Maharashtra", district="Pune", ward=None,
                                     locality_text=name, location_uncertain=True),
            )
        )
    return works


def build_evidence() -> dict[str, DeliveryEvidence]:
    """Delivery verdicts. Kasba Peth is flagged; Kothrud exercises the honesty guard."""
    ev: dict[str, DeliveryEvidence] = {}

    # Kasba Peth: three works claimed complete, nothing visible in imagery, flooding persists.
    for work_id in ("MP-PUN-2023-0412", "MP-PUN-2022-0188", "MP-PUN-2024-0031"):
        ev[work_id] = DeliveryEvidence(
            work_id=work_id,
            class_supported=True,
            status=DeliveryStatus.NOT_VISIBLE_PERSISTS,
            work_class="road",
            imagery_before_uri="fixture://ward12/before.png",
            imagery_after_uri="fixture://ward12/after.png",
            imagery_before_date=date(2023, 5, 1),
            imagery_after_date=date(2026, 6, 1),
            imagery_provider="stub",
            vision_model=None,
            reasoning="STUB VERDICT - no imagery was analysed. Replaced by S9.",
            confidence=0.0,
        )

    # Aundh: genuinely built, problem resolved -> must be SUPPRESSED, not recommended again.
    ev["MP-PUN-2023-0501"] = DeliveryEvidence(
        work_id="MP-PUN-2023-0501", class_supported=True,
        status=DeliveryStatus.DELIVERED_RESOLVED, work_class="road",
        imagery_provider="stub", reasoning="STUB VERDICT - replaced by S9.", confidence=0.0,
    )

    # Hadapsar: pipeline is not visually verifiable -> UNKNOWN, no verdict claimed.
    ev["MP-PUN-2023-0655"] = DeliveryEvidence(
        work_id="MP-PUN-2023-0655", class_supported=False,
        status=DeliveryStatus.UNKNOWN, work_class="pipeline",
        imagery_provider="stub",
        reasoning="Pipeline is not visually detectable at available resolution (spec s11).",
        confidence=0.0,
    )

    # Kothrud: drain, same honesty guard.
    ev["MP-PUN-2024-0102"] = DeliveryEvidence(
        work_id="MP-PUN-2024-0102", class_supported=False,
        status=DeliveryStatus.UNKNOWN, work_class="drain",
        imagery_provider="stub",
        reasoning="Drain is not visually detectable at available resolution (spec s11).",
        confidence=0.0,
    )
    return ev


def works_for_ward_index(idx: int) -> list[str]:
    return [w[0] for w in WORKS if w[1] == idx]
