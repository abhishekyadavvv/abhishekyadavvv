import datetime
import json
import math
import os
import urllib.request

USERNAME = os.environ.get("GITHUB_REPOSITORY_OWNER", "abhishekyadavvv")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUTPUT_FILE = "contribution-activity.svg"


def graphql_query(query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "contribution-chart-generator",
        },
        method="POST",
    )
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data:
            raise RuntimeError(data["errors"])
        return data["data"]


def fetch_contributions(username):
    now = datetime.datetime.now(datetime.timezone.utc)
    info = graphql_query(
        "query($login: String!) { user(login: $login) { createdAt } }",
        {"login": username},
    )
    created_year = int(info["user"]["createdAt"][:4])

    # All-time contributions (year by year)
    all_time = 0
    for year in range(created_year, now.year + 1):
        start = f"{year}-01-01T00:00:00Z"
        end = f"{year}-12-31T23:59:59Z"
        res = graphql_query(
            """
            query($login: String!, $from: DateTime!, $to: DateTime!) {
              user(login: $login) {
                contributionsCollection(from: $from, to: $to) {
                  contributionCalendar { totalContributions }
                }
              }
            }
            """,
            {"login": username, "from": start, "to": end},
        )
        all_time += res["user"]["contributionsCollection"]["contributionCalendar"]["totalContributions"]

    # Last 12 months window (from 1st of month, 11 months ago, to today)
    year, month = now.year, now.month - 11
    while month <= 0:
        month += 12
        year -= 1
    start_dt = datetime.datetime(year, month, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)

    res_12m = graphql_query(
        """
        query($login: String!, $from: DateTime!, $to: DateTime!) {
          user(login: $login) {
            contributionsCollection(from: $from, to: $to) {
              contributionCalendar {
                weeks {
                  contributionDays { date contributionCount }
                }
              }
            }
          }
        }
        """,
        {
            "login": username,
            "from": start_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "to": now.strftime("%Y-%m-%dT23:59:59Z"),
        },
    )

    months = []
    buckets = {}
    y, m = year, month
    for _ in range(12):
        key = f"{y:04d}-{m:02d}"
        months.append((y, m, key))
        buckets[key] = 0
        m += 1
        if m > 12:
            m = 1
            y += 1

    for week in res_12m["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in week["contributionDays"]:
            key = day["date"][:7]
            if key in buckets:
                buckets[key] += day["contributionCount"]

    return all_time, months, buckets, now


def nice_max(val):
    if val <= 10:
        return 10
    if val <= 20:
        return 20
    if val <= 50:
        return 50
    step = 10 ** int(math.log10(val))
    for mult in (1, 2, 3, 5, 6, 8, 10):
        candidate = mult * step
        if candidate >= val:
            return int(candidate)
    return int(math.ceil(val / 100.0) * 100)


def generate_svg(all_time, months, buckets, now):
    month_names = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    counts = [buckets[k] for _, _, k in months]
    last_12 = sum(counts)
    max_val = max(counts) if counts else 0
    best_idx = counts.index(max_val) if max_val > 0 else 11
    best_y, best_m, _ = months[best_idx]
    best_label = f"Best · {month_names[best_m]} {best_y}"
    y_max = nice_max(max_val)
    y_mid = y_max // 2
    refreshed = now.strftime("%-d %b %Y") if os.name != "nt" else now.strftime("%d %b %Y").lstrip("0")

    chart_x, chart_w = 62, 824
    chart_top, chart_bottom = 112, 255
    chart_h = chart_bottom - chart_top
    slot_w = chart_w / 12
    bar_w = 40

    bars_svg = []
    for i, (y, m, key) in enumerate(months):
        val = buckets[key]
        is_current = (i == 11)
        is_best = (i == best_idx and val > 0)
        cx = chart_x + slot_w * i + slot_w / 2
        bx = cx - bar_w / 2
        bh = (val / y_max) * chart_h if y_max > 0 else 0
        if val > 0 and bh < 6:
            bh = 6
        by = chart_bottom - bh

        if is_current:
            fill = "url(#currentGrad)"
            stroke = ' stroke="#c4b5fd" stroke-opacity="0.7" stroke-width="1.5" stroke-dasharray="4 3"'
        elif is_best:
            fill = "url(#bestGrad)"
            stroke = ""
        else:
            fill = "url(#barGrad)"
            stroke = ""

        if val > 0:
            bars_svg.append(
                f'  <rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{bh:.1f}" rx="8" fill="{fill}"{stroke}/>'
            )
        else:
            bars_svg.append(
                f'  <rect x="{bx:.1f}" y="{chart_bottom - 3}" width="{bar_w}" height="3" rx="1.5" fill="#2e2a45"/>'
            )

        val_color = "#f8d847" if is_best else "#f8fafc"
        bars_svg.append(
            f'  <text x="{cx:.1f}" y="{min(by, chart_bottom - 3) - 9:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="{val_color}">{val:,}</text>'
        )

        m_label = f"{month_names[m]} &apos;{str(y)[2:]}" if i == 0 else month_names[m]
        bars_svg.append(
            f'  <text x="{cx:.1f}" y="{chart_bottom + 22}" text-anchor="middle" font-size="12.5" font-weight="500" fill="#cbd5e1">{m_label}</text>'
        )
        if is_current:
            bars_svg.append(
                f'  <text x="{cx:.1f}" y="{chart_bottom + 37}" text-anchor="middle" font-size="10.5" fill="#94a3b8">so far</text>'
            )

    y_mid_pos = chart_bottom - chart_h / 2
    svg = f"""<svg width="920" height="316" viewBox="0 0 920 316" fill="none" xmlns="http://www.w3.org/2000/svg" font-family="Segoe UI, Ubuntu, -apple-system, sans-serif">
  <defs>
    <linearGradient id="borderGrad" x1="0" y1="0" x2="920" y2="316" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#fe428e"/>
      <stop offset="45%" stop-color="#6b2c5f" stop-opacity="0.7"/>
      <stop offset="100%" stop-color="#45d1c6" stop-opacity="0.75"/>
    </linearGradient>
    <radialGradient id="glowBg" cx="15%" cy="15%" r="55%">
      <stop offset="0%" stop-color="#fe428e" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="#141321" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="barGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ff4d94"/>
      <stop offset="100%" stop-color="#c056e8"/>
    </linearGradient>
    <linearGradient id="bestGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#f8d847"/>
      <stop offset="55%" stop-color="#f472b6"/>
      <stop offset="100%" stop-color="#e84393"/>
    </linearGradient>
    <linearGradient id="currentGrad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#ff4d94" stop-opacity="0.65"/>
      <stop offset="100%" stop-color="#a855f7" stop-opacity="0.45"/>
    </linearGradient>
  </defs>

  <rect x="2" y="2" width="916" height="312" rx="16" fill="#141321"/>
  <rect x="2" y="2" width="916" height="312" rx="16" fill="url(#glowBg)"/>
  <rect x="2" y="2" width="916" height="312" rx="16" stroke="url(#borderGrad)" stroke-width="1.8"/>

  <!-- Header -->
  <rect x="28" y="26" width="24" height="24" rx="6" fill="#e2e8f0" fill-opacity="0.92"/>
  <path d="M33 44 L38 39 L41 42 L47 34" stroke="#2563eb" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="62" y="45" font-size="21" font-weight="700" fill="#ff4d8d">Contribution Activity</text>
  <text x="28" y="68" font-size="13" fill="#94a3b8">Contributions per month · last 12 months · refreshed {refreshed}</text>

  <!-- Summary stats -->
  <text x="642" y="45" text-anchor="end" font-size="22" font-weight="700" fill="#a9fef7">{all_time:,}</text>
  <text x="642" y="66" text-anchor="end" font-size="12" fill="#94a3b8">All-time</text>

  <text x="762" y="45" text-anchor="end" font-size="22" font-weight="700" fill="#ff4d8d">{last_12:,}</text>
  <text x="762" y="66" text-anchor="end" font-size="12" fill="#94a3b8">Last 12 months</text>

  <text x="886" y="45" text-anchor="end" font-size="22" font-weight="700" fill="#f8d847">{max_val:,}</text>
  <text x="886" y="66" text-anchor="end" font-size="12" fill="#94a3b8">{best_label}</text>

  <!-- Gridlines -->
  <line x1="{chart_x}" y1="{chart_top}" x2="{chart_x + chart_w}" y2="{chart_top}" stroke="#334155" stroke-opacity="0.55" stroke-dasharray="3 5"/>
  <line x1="{chart_x}" y1="{y_mid_pos:.1f}" x2="{chart_x + chart_w}" y2="{y_mid_pos:.1f}" stroke="#334155" stroke-opacity="0.55" stroke-dasharray="3 5"/>
  <line x1="{chart_x}" y1="{chart_bottom}" x2="{chart_x + chart_w}" y2="{chart_bottom}" stroke="#475569" stroke-opacity="0.7"/>

  <text x="{chart_x - 10}" y="{chart_top + 4}" text-anchor="end" font-size="11.5" fill="#94a3b8">{y_max:,}</text>
  <text x="{chart_x - 10}" y="{y_mid_pos + 4:.1f}" text-anchor="end" font-size="11.5" fill="#94a3b8">{y_mid:,}</text>
  <text x="{chart_x - 10}" y="{chart_bottom + 4}" text-anchor="end" font-size="11.5" fill="#94a3b8">0</text>

  <!-- Bars -->
{chr(10).join(bars_svg)}
</svg>
"""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(svg)


if __name__ == "__main__":
    all_time, months, buckets, now = fetch_contributions(USERNAME)
    generate_svg(all_time, months, buckets, now)
