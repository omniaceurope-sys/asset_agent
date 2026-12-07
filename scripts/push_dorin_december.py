"""
Push December / Christmas assets to Dorin account 9043256297:
  - SI: 2 sitelinks + 1 CHRISTMAS promotion (sl)  linked to |SI|-* ENABLED campaigns
  - HR: 2 sitelinks + 1 CHRISTMAS promotion (hr)  linked to |HR|-* ENABLED campaigns

Promo runs 2026-12-07 to 2026-12-22, UP TO 40% off, landing /trgovina/.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

# push_aeon_uk_us rewraps sys.stdout as UTF-8 at import time — keep that wrapper.
from push_aeon_uk_us import _build_promotion_operation  # noqa: E402
from google_ads_assets import (  # noqa: E402
    init_google_ads_client,
    _build_sitelink_operation,
    _parse_partial_failures,
)

CUSTOMER_ID = "9043256297"
ACCOUNT_NAME = "Dorin sijaj"

# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------

SI_URL = "https://dorinsijaj.si/trgovina/"
HR_URL = "https://dorinsparkle.hr/trgovina/"

SI_SITELINKS = [
    {
        "title": "Decembrska akcija",
        "description1": "Do -40 % na sete in čistila",
        "description2": "Brezplačna dostava nad 50 €",
        "final_url": SI_URL,
    },
    {
        "title": "Praznični sijaj za dom",
        "description1": "Profesionalna čistila s popustom",
        "description2": "Zaloge so omejene",
        "final_url": SI_URL,
    },
]

HR_SITELINKS = [
    {
        "title": "Blagdanska akcija",
        "description1": "Do -40 % na setove i sredstva",
        "description2": "Besplatna dostava iznad 50 €",
        "final_url": HR_URL,
    },
    {
        "title": "Blagdanski sjaj za dom",
        "description1": "Profesionalna sredstva s popustom",
        "description2": "Zalihe su ograničene",
        "final_url": HR_URL,
    },
]

SI_PROMO = {
    "occasion": "CHRISTMAS",
    "discount_modifier": "UP_TO",
    "percent_off_pct": 40,
    "promotion_target": "Vsa čistila",
    "language_code": "sl",
    "redemption_start": "2026-12-07",
    "redemption_end": "2026-12-22",
    "final_url": SI_URL,
}

HR_PROMO = {
    "occasion": "CHRISTMAS",
    "discount_modifier": "UP_TO",
    "percent_off_pct": 40,
    "promotion_target": "Sva sredstva",
    "language_code": "hr",
    "redemption_start": "2026-12-07",
    "redemption_end": "2026-12-22",
    "final_url": HR_URL,
}


# ---------------------------------------------------------------------------
# Fail-fast character-limit check
# ---------------------------------------------------------------------------

def verify_limits():
    errors = []
    for market, sls in (("SI", SI_SITELINKS), ("HR", HR_SITELINKS)):
        for sl in sls:
            for field, limit in [("title", 25), ("description1", 35), ("description2", 35)]:
                v = sl[field]
                if len(v) > limit:
                    errors.append(f"{market} {field} ({len(v)}): {v!r}")
    for market, promo in (("SI", SI_PROMO), ("HR", HR_PROMO)):
        if len(promo["promotion_target"]) > 25:
            errors.append(
                f"{market} promotion_target ({len(promo['promotion_target'])}): "
                f"{promo['promotion_target']!r}"
            )
    if errors:
        print("CHARACTER LIMIT VIOLATIONS:")
        for e in errors:
            print(f"  x {e}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Campaign discovery
# ---------------------------------------------------------------------------

def fetch_enabled_campaigns(client, prefix: str) -> list[tuple[str, str]]:
    """Return [(resource_name, name)] for ENABLED campaigns whose name starts
    with the given prefix (e.g. '|SI|-' or '|HR|-')."""
    ga = client.get_service("GoogleAdsService")
    out = []
    q = """
        SELECT campaign.resource_name, campaign.name, campaign.status
        FROM campaign
        WHERE campaign.status = 'ENABLED'
    """
    for batch in ga.search_stream(customer_id=CUSTOMER_ID, query=q):
        for row in batch.results:
            if row.campaign.name.startswith(prefix):
                out.append((row.campaign.resource_name, row.campaign.name))
    return out


# ---------------------------------------------------------------------------
# Duplicate detection
# ---------------------------------------------------------------------------

def fetch_existing_sitelink_titles(client) -> set[str]:
    ga = client.get_service("GoogleAdsService")
    out: set[str] = set()
    for batch in ga.search_stream(customer_id=CUSTOMER_ID, query=(
        "SELECT asset.sitelink_asset.link_text FROM asset "
        "WHERE asset.type = 'SITELINK'"
    )):
        for row in batch.results:
            txt = row.asset.sitelink_asset.link_text
            if txt:
                out.add(txt.lower())
    return out


def _christmas_occasion_int(client) -> int:
    return int(client.enums.PromotionExtensionOccasionEnum.CHRISTMAS)


def fetch_existing_christmas_promo_keys(client) -> set[tuple[str, int, str]]:
    """Return a set of (language_code, percent_off_micros, final_url) keys
    for existing CHRISTMAS promo assets."""
    ga = client.get_service("GoogleAdsService")
    out = set()
    q = """
        SELECT
          asset.promotion_asset.occasion,
          asset.promotion_asset.language_code,
          asset.promotion_asset.percent_off,
          asset.final_urls
        FROM asset
        WHERE asset.type = 'PROMOTION'
    """
    christmas_enum = _christmas_occasion_int(client)
    for batch in ga.search_stream(customer_id=CUSTOMER_ID, query=q):
        for row in batch.results:
            if int(row.asset.promotion_asset.occasion) != christmas_enum:
                continue
            lang = row.asset.promotion_asset.language_code or ""
            pct = int(row.asset.promotion_asset.percent_off)
            url = row.asset.final_urls[0] if row.asset.final_urls else ""
            out.add((lang.lower(), pct, url.lower()))
    return out


# ---------------------------------------------------------------------------
# Push helpers
# ---------------------------------------------------------------------------

def dump_errors(resp):
    if not resp.partial_failure_error or not resp.partial_failure_error.details:
        return
    from google.ads.googleads.v24.errors.types.errors import GoogleAdsFailure  # noqa: PLC0415
    for detail in resp.partial_failure_error.details:
        failure = GoogleAdsFailure()
        failure_pb = type(failure).pb(failure)
        detail.Unpack(failure_pb)
        failure = type(failure).wrap(failure_pb)
        for err in failure.errors:
            print(f"    err: {err.message}")


def push_mutate(client, operations, label_fn):
    svc = client.get_service("AssetService")
    req = client.get_type("MutateAssetsRequest")
    req.customer_id = CUSTOMER_ID
    req.operations.extend(operations)
    req.partial_failure = True
    resp = svc.mutate_assets(request=req)
    failed = _parse_partial_failures(resp, operations)
    rns = []
    for i, r in enumerate(resp.results):
        if i in failed or not r.resource_name:
            print(f"  x {label_fn(i)} (API rejected)")
            rns.append(None)
        else:
            print(f"  + {label_fn(i)}")
            rns.append(r.resource_name)
    if any(i in failed for i in range(len(operations))):
        dump_errors(resp)
    return rns


def link_at_campaign_level(client, campaign_rn, asset_rns, field_type_str, label_fn):
    svc = client.get_service("CampaignAssetService")
    field_type = getattr(client.enums.AssetFieldTypeEnum, field_type_str)

    operations = []
    op_to_asset_idx = []
    for i, rn in enumerate(asset_rns):
        if rn is None:
            continue
        op = client.get_type("CampaignAssetOperation")
        ca = op.create
        ca.campaign = campaign_rn
        ca.asset = rn
        ca.field_type = field_type
        operations.append(op)
        op_to_asset_idx.append(i)

    if not operations:
        return 0, 0

    try:
        req = client.get_type("MutateCampaignAssetsRequest")
        req.customer_id = CUSTOMER_ID
        req.operations.extend(operations)
        req.partial_failure = True
        resp = svc.mutate_campaign_assets(request=req)
    except Exception as e:
        print(f"  x Campaign-level link batch failed - {e}")
        return 0, len(operations)

    failed_idx = _parse_partial_failures(resp, operations)
    linked, failed = 0, 0
    for j in range(len(resp.results)):
        orig_i = op_to_asset_idx[j]
        if j in failed_idx:
            # Silently skip "already exists" errors — Google returns them when
            # the asset is already linked to this campaign.
            failed += 1
        else:
            print(f"    + link {label_fn(orig_i)}")
            linked += 1
    return linked, failed


# ---------------------------------------------------------------------------
# Market workflow
# ---------------------------------------------------------------------------

def push_market(client, market: str, prefix: str, sitelinks, promo, existing_titles,
                existing_promo_keys):
    print("\n" + "=" * 70)
    print(f"MARKET: {market}  (campaigns matching {prefix!r})")
    print("=" * 70)

    campaigns = fetch_enabled_campaigns(client, prefix)
    if not campaigns:
        print(f"  WARN: no ENABLED campaigns with prefix {prefix!r} - skipping linking")
    else:
        print(f"Target campaigns ({len(campaigns)}):")
        for _, name in campaigns:
            print(f"  - {name}")

    # ---------- Sitelinks ----------
    to_push_sl = [sl for sl in sitelinks if sl["title"].lower() not in existing_titles]
    skipped_sl = [sl for sl in sitelinks if sl["title"].lower() in existing_titles]
    for sl in skipped_sl:
        print(f"  o sitelink '{sl['title']}' already exists (will be reused if found)")

    print(f"\nCreating sitelinks ({len(to_push_sl)} new)...")
    new_sl_rns = []
    if to_push_sl:
        ops = [_build_sitelink_operation(client, sl) for sl in to_push_sl]
        new_sl_rns = push_mutate(
            client, ops,
            lambda i: f"{to_push_sl[i]['title']} -> {to_push_sl[i]['final_url']}"
        )

    # Build the final list of sitelink RNs (new + reused) in original order
    # For reused ones we need to re-fetch their resource names
    reused_sl_rns_map = fetch_existing_sitelink_rn_map(client) if skipped_sl else {}
    final_sl = []
    new_iter = iter(new_sl_rns)
    for sl in sitelinks:
        key = sl["title"].lower()
        if key in existing_titles:
            final_sl.append((reused_sl_rns_map.get(key), sl["title"]))
        else:
            final_sl.append((next(new_iter), sl["title"]))

    rns_only = [rn for rn, _ in final_sl]
    titles_only = [t for _, t in final_sl]

    print("\nLinking sitelinks at campaign level...")
    sl_total_linked = 0
    for camp_rn, camp_name in campaigns:
        linked, failed = link_at_campaign_level(
            client, camp_rn, rns_only, "SITELINK",
            lambda i: f"[{camp_name}] {titles_only[i]}"
        )
        sl_total_linked += linked

    # ---------- Promotion ----------
    promo_key = (
        promo["language_code"].lower(),
        int(promo["percent_off_pct"] * 10_000),
        promo["final_url"].lower(),
    )
    pr_rn = None
    if promo_key in existing_promo_keys:
        # find & reuse
        print("\n  o CHRISTMAS promo (same lang/pct/url) already exists - reusing")
        pr_rn = find_promo_by_key(client, promo_key)
    else:
        print("\nCreating CHRISTMAS promotion...")
        op = _build_promotion_operation(client, promo)
        rns = push_mutate(
            client, [op],
            lambda i: (
                f"CHRISTMAS up-to-{promo['percent_off_pct']}% "
                f"({promo['language_code']}) -> {promo['final_url']}"
            ),
        )
        pr_rn = rns[0]

    pr_total_linked = 0
    if pr_rn:
        print("\nLinking promotion at campaign level...")
        for camp_rn, camp_name in campaigns:
            linked, failed = link_at_campaign_level(
                client, camp_rn, [pr_rn], "PROMOTION",
                lambda i: (
                    f"[{camp_name}] CHRISTMAS up-to-{promo['percent_off_pct']}%"
                ),
            )
            pr_total_linked += linked

    return {
        "market": market,
        "sl_new": sum(1 for rn in new_sl_rns if rn),
        "sl_reused": len(skipped_sl),
        "sl_links": sl_total_linked,
        "pr_new": 0 if promo_key in existing_promo_keys else (1 if pr_rn else 0),
        "pr_reused": 1 if promo_key in existing_promo_keys else 0,
        "pr_links": pr_total_linked,
    }


def fetch_existing_sitelink_rn_map(client) -> dict[str, str]:
    ga = client.get_service("GoogleAdsService")
    out: dict[str, str] = {}
    for batch in ga.search_stream(customer_id=CUSTOMER_ID, query=(
        "SELECT asset.resource_name, asset.sitelink_asset.link_text FROM asset "
        "WHERE asset.type = 'SITELINK'"
    )):
        for row in batch.results:
            txt = row.asset.sitelink_asset.link_text
            if txt:
                out[txt.lower()] = row.asset.resource_name
    return out


def find_promo_by_key(client, key: tuple[str, int, str]) -> str | None:
    ga = client.get_service("GoogleAdsService")
    christmas_enum = _christmas_occasion_int(client)
    q = """
        SELECT
          asset.resource_name,
          asset.promotion_asset.occasion,
          asset.promotion_asset.language_code,
          asset.promotion_asset.percent_off,
          asset.final_urls
        FROM asset
        WHERE asset.type = 'PROMOTION'
    """
    for batch in ga.search_stream(customer_id=CUSTOMER_ID, query=q):
        for row in batch.results:
            if int(row.asset.promotion_asset.occasion) != christmas_enum:
                continue
            lang = (row.asset.promotion_asset.language_code or "").lower()
            pct = int(row.asset.promotion_asset.percent_off)
            url = (row.asset.final_urls[0] if row.asset.final_urls else "").lower()
            if (lang, pct, url) == key:
                return row.asset.resource_name
    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    verify_limits()
    client = init_google_ads_client()
    print(f"Account: {CUSTOMER_ID} ({ACCOUNT_NAME})")

    existing_titles = fetch_existing_sitelink_titles(client)
    existing_promos = fetch_existing_christmas_promo_keys(client)

    si = push_market(client, "SI", "|SI|-", SI_SITELINKS, SI_PROMO,
                     existing_titles, existing_promos)
    hr = push_market(client, "HR", "|HR|-", HR_SITELINKS, HR_PROMO,
                     existing_titles, existing_promos)

    print("\n" + "=" * 70)
    print(f"SUMMARY  -  {CUSTOMER_ID} ({ACCOUNT_NAME})")
    print("=" * 70)
    for s in (si, hr):
        print(
            f"  [{s['market']}]  sitelinks: {s['sl_new']} new / {s['sl_reused']} reused, "
            f"{s['sl_links']} campaign links"
        )
        print(
            f"        promo:    {s['pr_new']} new / {s['pr_reused']} reused, "
            f"{s['pr_links']} campaign links"
        )
    print("=" * 70)
    print("Done.")


if __name__ == "__main__":
    main()
