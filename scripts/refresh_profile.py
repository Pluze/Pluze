"""Refresh the profile README from public GitHub data."""

import html
import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from itertools import count
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
LOGIN = "Pluze"
GITHUB = "https://github.com"
PROFILE = f"{GITHUB}/{LOGIN}"
SELF = f"{LOGIN}/{LOGIN}".casefold()
PUBLIC_MERGES = f"author:{LOGIN} is:pr is:merged is:public -repo:{LOGIN}/{LOGIN}"
MARKDOWN = str.maketrans({c: f"&#{ord(c)};" for c in "[]|*_\x60~\\!"})
CONTRIBUTION_TYPES = {
    "commitContributionsByRepository": "Commits",
    "pullRequestContributionsByRepository": "Pull requests opened",
    "issueContributionsByRepository": "Issues opened",
    "pullRequestReviewContributionsByRepository": "PR reviews",
}


def github(endpoint, *, body=None, **params):
    headers = {
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"{LOGIN}-profile",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    query = "?" + urlencode(params) if params else ""
    data = json.dumps(body).encode() if body is not None else None
    request = Request(f"https://api.github.com/{endpoint}{query}", data=data, headers=headers)
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def label(value):
    return html.escape(" ".join(value.split())).translate(MARKDOWN)


def summary(value, limit=140):
    value = " ".join(value.split())
    if len(value) > limit:
        value = value[:limit - 1].rsplit(" ", 1)[0] + "…"
    return label(value)


def link(title, url):
    parsed = urlsplit(url or "")
    if parsed.scheme != "https" or not parsed.hostname or any(c in url for c in "<>\r\n"):
        return label(title)
    return f"[{label(title)}](<{url}>)"


def repositories():
    result = []
    for page in count(1):
        batch = github(f"users/{LOGIN}/repos", type="owner", per_page=100, page=page)
        result.extend(repo for repo in batch if not (
            repo["private"] or repo["fork"] or repo["archived"] or repo["disabled"]
            or repo["full_name"].casefold() == SELF
        ))
        if len(batch) < 100:
            return result


def contributions():
    selections = "\n".join(
        f"""{field}(maxRepositories: 100) {{
            repository {{ nameWithOwner isPrivate }}
            contributions {{ totalCount }}
          }}"""
        for field in CONTRIBUTION_TYPES
    )
    query = f"""query($login: String!) {{
      user(login: $login) {{
        contributionsCollection {{
          {selections}
        }}
      }}
    }}"""
    result = github("graphql", body={"query": query, "variables": {"login": LOGIN}})
    if result.get("errors"):
        raise RuntimeError(result["errors"])
    collection = result["data"]["user"]["contributionsCollection"]
    totals = {}
    touched = {}
    for field, name in CONTRIBUTION_TYPES.items():
        groups = [
            group for group in collection[field]
            if not group["repository"]["isPrivate"]
            and group["repository"]["nameWithOwner"].casefold() != SELF
        ]
        totals[name] = sum(group["contributions"]["totalCount"] for group in groups)
        for group in groups:
            repo = group["repository"]["nameWithOwner"]
            touched[repo.casefold()] = repo
    return totals, touched


def latest_release(repo):
    releases = github(f"repos/{repo['full_name']}/releases", per_page=5)
    for release in releases:
        if not release["draft"] and not release["prerelease"] and release["published_at"]:
            return (release["published_at"], repo["full_name"], "Release",
                    release["name"] or release["tag_name"], release["html_url"])
    return None


def recent_work(projects, today):
    earliest = today - timedelta(days=90)
    result = github("search/issues", q=f"{PUBLIC_MERGES} merged:>={earliest}",
                    sort="updated", order="desc", per_page=100)
    if result["incomplete_results"]:
        raise RuntimeError("GitHub returned incomplete pull request results.")
    events = []
    for item in result["items"]:
        if merged := item["pull_request"]["merged_at"]:
            repo = item["repository_url"].split("/repos/", 1)[1]
            events.append((merged, repo, "Merged PR", item["title"], item["html_url"]))
    active = sorted(projects, key=lambda repo: repo["pushed_at"] or "", reverse=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        events.extend(release for release in pool.map(latest_release, active[:12]) if release)
    events.extend(
        (repo["pushed_at"], repo["full_name"], "Repository update", "Browse changes",
         f"{repo['html_url']}/commits/{repo['default_branch']}")
        for repo in active if repo["pushed_at"]
    )
    results = []
    seen = set()
    # Prefer concrete releases and PRs over generic push dates for each repository.
    ordered = sorted(events, reverse=True)
    ordered.sort(key=lambda event: event[2] == "Repository update")
    for event in ordered:
        date, repo, *_ = event
        if date[:10] < earliest.isoformat() or repo.casefold() in seen:
            continue
        seen.add(repo.casefold())
        results.append(event)
        if len(results) == 5:
            break
    return sorted(results, reverse=True)


def project_index(projects):
    projects = sorted(projects, key=lambda repo: repo["name"].casefold())
    lines = ["## Public projects", ""]
    if projects:
        lines.extend(["| Repository | Primary language | What it does |",
                      "| :-- | :-- | :-- |"])
        for repo in projects:
            description = summary(repo["description"]) if repo["description"] else "—"
            if repo["homepage"] and (website := link("Demo", repo["homepage"])).startswith("["):
                description = f"{description} · {website}" if description != "—" else website
            lines.append(f"| {link(repo['name'], repo['html_url'])} | {label(repo['language'] or '—')} | {description} |")
        lines.append("")
    lines.append(f"[Browse repositories and forks]({PROFILE}?tab=repositories)")
    return "\n".join(lines)


def work_section(events):
    lines = ["## Recent work", "", "| Date | Repository | Update |", "| :-- | :-- | :-- |"]
    for date, repo, kind, title, url in events:
        clean_title = " ".join(title.split())
        if len(clean_title) > 88:
            clean_title = clean_title[:87].rsplit(" ", 1)[0] + "…"
        name = repo.split("/", 1)[1] if repo.casefold().startswith(f"{LOGIN.casefold()}/") else repo
        lines.append(f"| {date[:10]} | {link(name, f'{GITHUB}/{repo}')} | {kind} · {link(clean_title, url)} |")
    return "\n".join(lines)


def contribution_section(totals, touched):
    lines = ["## Public contributions", "", f"Past year · **{len(touched):,} public repositories**", ""]
    counts = [f"**{value:,}** {kind.lower()}" for kind, value in totals.items() if value]
    if counts:
        lines.extend([" · ".join(counts), ""])
    external = sorted(
        (repo for repo in touched.values() if repo.split("/", 1)[0].casefold() != LOGIN.casefold()),
        key=str.casefold,
    )
    if external:
        lines.extend([
            "Outside my repositories · " + " · ".join(link(repo, f"{GITHUB}/{repo}") for repo in external[:6]),
            "",
        ])
    search = urlencode({"q": PUBLIC_MERGES})
    lines.append(f"[GitHub contribution calendar]({PROFILE}#js-contribution-activity-description) · "
                 f"[Public merged pull requests]({GITHUB}/pulls?{search})")
    return "\n".join(lines)


def save(path, content):
    path = ROOT / path
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")


def main():
    profile = github(f"users/{LOGIN}")
    projects = repositories()
    totals, touched = contributions()
    today = datetime.now(timezone.utc).date()
    events = recent_work(projects, today)
    week = today - timedelta(days=today.weekday())
    name = profile["name"] or LOGIN
    alt = html.escape(f"{name} (@{LOGIN}) · Animated biosignals and analog front end")
    lines = [
        "<!-- Generated by scripts/refresh_profile.py. -->",
        f'<img alt="{alt}" src="assets/cover.svg" width="960">',
    ]
    if bio := profile["bio"]:
        lines.append(label(bio.replace(" | ", " · ")))
    if events:
        lines.append(work_section(events))
    lines.extend([
        contribution_section(totals, touched),
        project_index(projects),
        f'<sub>Auto-updated · Week of {week.isoformat()} · '
        f'<a href="{PROFILE}/{LOGIN}/actions/workflows/refresh-profile.yml">GitHub Actions</a></sub>',
    ])
    save("README.md", "\n\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
