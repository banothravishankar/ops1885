"""Rider analytics + optional Claude summary. Works offline; the AI text needs ANTHROPIC_API_KEY."""

import os, json, urllib.request


def forecast(values, days=14):
    n = len(values)
    if n < 7:
        return [round(values[-1])] * days if values else []
    xm, ym = (n - 1) / 2, sum(values) / n
    den = sum((i - xm) ** 2 for i in range(n)) or 1
    slope = sum((i - xm) * (v - ym) for i, v in enumerate(values)) / den
    return [max(0, round(ym + slope * (n + k - xm))) for k in range(days)]


def analyze(rows, fines, expiring):
    """rows: {rid: [(day, orders, on_time), ...]} sorted by day (last 28 days)."""
    avgs = {}
    for rid, r in rows.items():
        avgs[rid] = sum(o for _, o, _ in r) / max(len(r), 1)
    fleet = (sum(avgs.values()) / len(avgs)) if avgs else 1
    out = []
    for rid, r in rows.items():
        orders = sum(o for _, o, _ in r)
        ot = sum(t for _, _, t in r)
        pct = ot / orders * 100 if orders else 0
        recent, prev = r[-14:], r[:-14]
        rs = sum(o for _, o, _ in recent) / 14
        ps = (sum(o for _, o, _ in prev) / 14) if prev else rs
        trend = (rs - ps) / ps * 100 if ps else 0
        perf = min(avgs[rid] / (fleet * 1.2), 1) * 60 + pct / 100 * 40
        risk, why = 0, []
        if trend < -20:
            risk += 35
            why.append(f"orders down {abs(trend):.0f}% vs prior 2 weeks")
        elif trend < -10:
            risk += 15
            why.append(f"orders down {abs(trend):.0f}%")
        if pct < 88:
            risk += 20
            why.append(f"on-time only {pct:.0f}%")
        if fines.get(rid, 0) >= 2:
            risk += 15
            why.append(f"{fines[rid]} fines this period")
        if len(recent) < 8:
            risk += 25
            why.append(f"worked {len(recent)} of last 14 days")
        if expiring.get(rid):
            risk += 10
            why.append("document expiring soon")
        out.append(
            dict(
                rid=rid,
                avg=round(avgs[rid], 1),
                ontime=round(pct, 1),
                trend=round(trend, 1),
                score=round(perf),
                risk=risk,
                level="High" if risk >= 50 else "Medium" if risk >= 25 else "Low",
                why=", ".join(why) or "no concerns",
            )
        )
    return sorted(out, key=lambda x: -x["risk"])


def summary_text(stats):
    """stats: dict of facts. Uses Claude if a key is set, otherwise a rule-based summary."""
    key = os.environ.get("ANTHROPIC_API_KEY")
    if key:
        try:
            body = json.dumps(
                {
                    "model": os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
                    "max_tokens": 500,
                    "messages": [
                        {
                            "role": "user",
                            "content": "You are an operations analyst for a UAE delivery company. "
                            "From these facts give 5 short, actionable insights for management:\n"
                            + json.dumps(stats),
                        }
                    ],
                }
            ).encode()
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                body,
                {
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=40) as r:
                return "".join(
                    b.get("text", "") for b in json.load(r)["content"]
                ), "Claude"
        except Exception as e:
            return (
                f"Claude call failed ({e}). Showing rule-based summary instead.\n"
                + summary_text({**stats, "_nokey": 1})[0],
                "rules",
            )
    s = stats
    lines = [
        f"Last 28 days: {s['orders']:,} orders, on-time {s['ontime']}%.",
        f"Next 14 days forecast: about {s['forecast_total']:,} orders ({s['forecast_dir']} vs the last 14 days).",
        f"{s['high']} riders are high attrition risk; start with {', '.join(s['top_risk']) or 'none'}.",
        f"Best performers: {', '.join(s['top_perf'])}. Consider recognising them in the bonus round.",
        f"{s['expiring']} documents expire within 60 days; clear these before they block riders from working.",
    ]
    return "\n".join(lines), "rules"
