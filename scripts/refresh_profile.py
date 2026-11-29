"""Generate the English profile from public project sources."""

import html
import json
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from profile_banner import banner


ROOT = Path(__file__).resolve().parents[1]
OWNER = "Pluze"
GITHUB = "https://github.com"
GOLDBACH = "https://www.movan.tech/goldbach"
GOLDBACH_REPO = "CGandGameEngineLearner/goldbach-proofs"
RESEARCH_CACHE = ROOT / "assets" / "goldbach.json"
ENTITIES = str.maketrans({c: f"&#{ord(c)};" for c in "[]|*_`~\\"})


def request_json(base, endpoint, headers, **params):
    query = "?" + urlencode(params) if params else ""
    request = Request(f"{base}/{endpoint}{query}", headers=headers)
    with urlopen(request, timeout=12) as response:
        return json.load(response)


def github(endpoint, **params):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"{OWNER}-profile",
    }
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    return request_json("https://api.github.com", endpoint, headers, **params)


def label(text):
    return html.escape(" ".join(text.split())).translate(ENTITIES)


def english(text, fallback=""):
    text = " ".join((text or "").split())
    return text if text and all(c.isascii() or not c.isalpha() for c in text) else fallback


def public_projects():
    projects = []
    page = 1
    while True:
        batch = github(f"users/{OWNER}/repos", type="owner", per_page=100, page=page)
        projects.extend(item for item in batch if item["visibility"] == "public"
                        and not item.get("disabled") and item["name"].casefold() != OWNER.casefold())
        if len(batch) < 100:
            return projects
        page += 1


def github_search(endpoint, query, **params):
    result = github(f"search/{endpoint}", q=query, **params)
    if result["incomplete_results"]:
        raise RuntimeError(f"GitHub returned incomplete {endpoint} results.")
    return result


def goldbach_points():
    offset = 0
    while True:
        page = request_json(GOLDBACH, "api/rankings", {"User-Agent": f"{OWNER}-profile"},
                            mode="all_time", offset=offset, limit=50)
        for item in page["items"]:
            if item["handle"].casefold() == OWNER.casefold():
                return {key: int(item[key]) for key in ("accepted", "cuts", "points")}
        if not page["has_more"]:
            return {"accepted": 0, "cuts": 0, "points": 0}
        if not page["items"]:
            raise ValueError("The Goldbach rankings page did not advance.")
        offset += len(page["items"])


def research():
    try:
        results = goldbach_points()
    except (URLError, TimeoutError, ValueError, KeyError) as error:
        print(f"Goldbach rankings unavailable ({type(error).__name__}).")
        return json.loads(RESEARCH_CACHE.read_text(encoding="utf-8")) if RESEARCH_CACHE.exists() else None
    write_changed(RESEARCH_CACHE, json.dumps(results, indent=2, sort_keys=True) + "\n")
    return results


def project_link(item):
    return f"[{label(item['name'])}]({item['html_url']})"


def introduction(profile, originals):
    paragraphs = []
    if bio := english(profile.get("bio")):
        paragraphs.append(label(bio.replace(" | ", " · ")))
    primary = Counter(
        item["language"] for item in originals if item.get("language") and not item["archived"]
    )
    languages = sorted(primary, key=lambda item: (-primary[item], item.casefold()))[:3]
    if languages:
        stack = " · ".join(f"`{language}`" for language in languages)
        paragraphs.append(f"Most common primary languages in my public projects · {stack}")
    return paragraphs


def featured_projects(originals):
    featured = sorted(
        (item for item in originals if not item["archived"] and english(item.get("description"))),
        key=lambda item: (item["pushed_at"] or "", item["stargazers_count"], item["name"].casefold()),
        reverse=True,
    )[:6]
    lines = ["## Selected projects", "", "| Project | Stack | Overview |", "| --- | --- | --- |"]
    for item in featured:
        language = label(item.get("language") or "—")
        description = label(english(item.get("description")))
        homepage = (item.get("homepage") or "").strip()
        if re.fullmatch(r"https://[^\s<>()]+", homepage) and urlsplit(homepage).hostname:
            description += f" · [Website]({homepage})"
        lines.append(f"| {project_link(item)} | {language} | {description} |")
    return "\n".join(lines)


def recent_work(items):
    eligible = [item for item in items if item["pull_request"].get("merged_at")]
    eligible.sort(key=lambda item: item["pull_request"]["merged_at"], reverse=True)
    lines = ["## Recent merged pull requests", ""]
    per_repo = Counter()
    for item in eligible:
        url = urlsplit(item["html_url"])
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)", url.path)
        if not match or url.scheme != "https" or url.netloc != "github.com":
            continue
        repo, number = match.groups()
        if repo.casefold() == f"{OWNER}/{OWNER}".casefold() or per_repo[repo] == 3:
            continue
        per_repo[repo] += 1
        title = label(english(item["title"], f"Pull request #{number}"))
        date = item["pull_request"]["merged_at"][:10]
        lines.append(f"- [{title}]({GITHUB}{url.path}) · `{repo}` · {date}")
        if sum(per_repo.values()) == 6:
            break
    lines.extend(["", f"[Browse public pull requests]({GITHUB}/pulls?q=author%3A{OWNER}+is%3Amerged+is%3Apublic)"])
    return "\n".join(lines)


def formal_mathematics(points, commits):
    lines = ["## Formal mathematics", ""]
    if points is not None:
        lines.extend([
            "| Accepted proofs | Adopted splits | Goldbach desk points |",
            "| ---: | ---: | ---: |",
            f"| {points['accepted']} | {points['cuts']} | {points['points']} |",
        ])
    if commits:
        lines.append("")
    for item in commits[:4]:
        sha = item["sha"]
        if re.fullmatch(r"[0-9a-f]{40}", sha):
            title = label(english(item["commit"]["message"].split("\n", 1)[0], sha[:8]))
            lines.append(f"- [{title}]({GITHUB}/{GOLDBACH_REPO}/commit/{sha})")
    lines.extend(["", f"[Goldbach contribution board]({GOLDBACH}/#rankings) · [Verification records]({GOLDBACH}/#records)"])
    return "\n".join(lines)


def project_index(originals, forks):
    lines = ["## Full project index", ""]
    for heading, group in [("Original repositories", originals), ("Public forks", forks)]:
        lines.extend(["<details>", f"<summary>{heading} ({len(group)})</summary>", ""])
        for item in sorted(group, key=lambda item: (item["archived"], item["name"].casefold())):
            extras = [label(item["language"])] if item.get("language") else []
            if item["archived"]:
                extras.append("Archived")
            lines.append("- " + " · ".join([project_link(item), *extras]))
        lines.extend(["", "</details>", ""])
    return "\n".join(lines).rstrip()


def write_changed(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")


def main():
    profile = github(f"users/{OWNER}")
    projects = public_projects()
    originals = [item for item in projects if not item["fork"]]
    forks = [item for item in projects if item["fork"]]
    pull_requests = github_search("issues", f"author:{OWNER} is:pr is:merged is:public",
                                  sort="updated", order="desc", per_page=100)
    proof_commits = github_search("commits", f"repo:{GOLDBACH_REPO} author:{OWNER}",
                                  sort="author-date", order="desc", per_page=8)["items"]
    points = research()
    name = english(profile.get("name"), OWNER)
    metrics = [("Original projects", len(originals)), ("Public merged PRs", pull_requests["total_count"])]
    metrics.append(("Goldbach desk points", points["points"]) if points else ("Public forks", len(forks)))
    for theme in ("light", "dark"):
        write_changed(ROOT / "assets" / f"profile-{theme}.svg", banner(name, OWNER, metrics, theme))
    alt = "; ".join([name, *(f"{value} {title.lower()}" for title, value in metrics)])
    today = datetime.now(timezone.utc).date()
    week = today - timedelta(days=today.weekday())
    sections = [
        "<!-- Generated by scripts/refresh_profile.py. -->",
        f"""<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/profile-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/profile-light.svg">
  <img alt="{html.escape(alt)}" src="assets/profile-light.svg" width="880">
</picture>""",
    ]
    sections.extend(introduction(profile, originals))
    sections.extend([
        featured_projects(originals),
        formal_mathematics(points, proof_commits),
        recent_work(pull_requests["items"]),
        project_index(originals, forks),
        "---",
        f"Public data checked the week of {week.isoformat()} (UTC). "
        f"[Refresh workflow]({GITHUB}/{OWNER}/{OWNER}/actions/workflows/refresh-profile.yml)",
    ])
    write_changed(ROOT / "README.md", "\n\n".join(sections) + "\n")


if __name__ == "__main__":
    main()
