"""Vectorized synthetic delivery metrics at the approved daily grain."""
import numpy as np
import pandas as pd
from .allocation import allocate_integer


def _bounded_rate(rng, low, high, rank):
    """Interpolate from configured bounds with bounded day-to-day variation."""
    return low + (high - low) * np.clip(rank + rng.normal(0, .13, len(rank)), .02, .98)


def _nullable(values, applicable):
    return pd.Series(values, dtype="Int64").mask(~applicable)


def simulate_metrics(daily, cents, month, config, assumptions, rng):
    """Generate the funnel; all count dependencies are explicit and bounded."""
    n = len(daily)
    paid = daily.channel.ne("Organic").to_numpy()
    video = daily.is_video.to_numpy()
    social = daily.subchannel.isin(["Paid Social", "Organic Social"]).to_numpy()
    programmatic = daily.channel.eq("Programmatic").to_numpy()
    ctv = daily.device_type.eq("Connected TV").to_numpy()
    cost_rank = daily.region_name.map(assumptions["regional_cost_rank"]).to_numpy()
    # Persistent differences across source, market and targeting, plus daily noise.
    source_rank = ((daily.source_id.to_numpy() * 7) % 11) / 10
    cpm = _bounded_rate(rng, daily.cpm_min.to_numpy(), daily.cpm_max.to_numpy(),
                        .65 * cost_rank + .35 * source_rank)
    impressions = np.zeros(n, dtype=np.int64)
    impressions[paid] = np.rint(cents[paid] * 10 / cpm[paid]).astype(np.int64)
    # Organic is independent of spend: a modest growth scenario relative to paid volume.
    share = np.interp(month, [1,12], [assumptions["organic_share_of_paid_impressions_january"],
                                       assumptions["organic_share_of_paid_impressions_december"]])
    organic_total = round(impressions.sum() * share)
    regions = config["strategy"]["regional_allocation"]
    for region, total in zip(regions, allocate_integer(organic_total, list(regions.values()))):
        ix = np.flatnonzero(~paid & daily.region_name.eq(region).to_numpy())
        impressions[ix] = allocate_integer(int(total), daily.weight.iloc[ix])
    intent = daily.primary_kpi.isin(["Clicks", "Conversions"]).to_numpy()
    retarget = daily.targeting_type.eq("Retargeting").to_numpy()
    rank = np.clip(.35 + .22 * intent + .23 * retarget + .15 * source_rank, 0, 1)
    ctr = _bounded_rate(rng, daily.ctr_min.to_numpy(), daily.ctr_max.to_numpy(), rank)
    cvr = _bounded_rate(rng, daily.cvr_min.to_numpy(), daily.cvr_max.to_numpy(), rank)
    clicks = rng.binomial(impressions, np.where(ctv, 0, ctr))
    conversions = rng.binomial(clicks, cvr)
    def draw(parent, name):
        lo, hi = assumptions[name]
        return rng.binomial(parent, rng.uniform(lo, hi, n))
    views = draw(impressions, "video_view_rate")
    completions = draw(views, "video_completion_rate")
    interactions = draw(impressions, "social_interaction_rate")
    like_share, comment_share, _ = assumptions["interaction_mix"]
    likes = rng.binomial(interactions, like_share)
    comments = rng.binomial(interactions - likes, comment_share / (1-like_share))
    shares = interactions - likes - comments
    measurable = draw(impressions, "measurable_impression_rate")
    viewable = draw(measurable, "viewability_rate")
    # Simplified paid web attribution: sessions contain all click-attributed purchases.
    sessions = conversions + draw(clicks - conversions, "click_to_session_rate")
    engaged = conversions + draw(sessions - conversions, "session_engagement_rate")
    web = paid & ~ctv
    frame = pd.DataFrame({
        "actual_spend_cents": cents, "impressions": impressions, "clicks": clicks,
        "conversions": conversions, "video_views": _nullable(views, video),
        "video_completions": _nullable(completions, video),
        "likes": _nullable(likes, social), "comments": _nullable(comments, social),
        "shares": _nullable(shares, social),
        "measurable_impressions": _nullable(measurable, programmatic),
        "viewable_impressions": _nullable(viewable, programmatic),
        "attributed_sessions": _nullable(sessions, web),
        "engaged_sessions": _nullable(engaged, web),
    })
    return frame
