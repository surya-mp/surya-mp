
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "config.yml"
README_FILE = ROOT / "README.md"

START_MARKER = "<!-- PROJECTS:START -->"
END_MARKER = "<!-- PROJECTS:END -->"

GITHUB_API = "https://api.github.com"


def load_config():
    """Load portfolio configuration."""

    with open(CONFIG_FILE, "r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    if not config or not config.get("username"):
        raise ValueError("GitHub username is missing in config.yml")

    return config


def github_request(url):
    """Make an authenticated GitHub API request."""

    token = os.getenv("GITHUB_TOKEN")

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GitHub-Portfolio-Generator"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    request = urllib.request.Request(url, headers=headers)

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))

    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"GitHub API error ({error.code}): {body}"
        ) from error

    except urllib.error.URLError as error:
        raise RuntimeError(
            f"Unable to connect to GitHub: {error.reason}"
        ) from error


def fetch_repositories(username):
    """Retrieve all public repositories owned by a user."""

    repositories = []
    page = 1

    while True:
        url = (
            f"{GITHUB_API}/users/{username}/repos"
            f"?type=owner&per_page=100&page={page}"
            f"&sort=updated&direction=desc"
        )

        result = github_request(url)

        if not result:
            break

        repositories.extend(result)

        if len(result) < 100:
            break

        page += 1

    print(f"Retrieved {len(repositories)} repositories.")

    return repositories


def filter_repositories(repositories, config):
    """Apply repository filtering preferences."""

    filters = config.get("filters", {})

    include_forks = filters.get("include_forks", False)
    include_archived = filters.get("include_archived", False)
    include_empty = filters.get("include_empty", False)

    excluded = set(
        filters.get("exclude_repositories", [])
    )

    filtered = []

    for repo in repositories:

        if repo["name"] in excluded:
            continue

        if repo.get("private", False):
            continue

        if repo.get("disabled", False):
            continue

        if not include_forks and repo.get("fork", False):
            continue

        if not include_archived and repo.get("archived", False):
            continue

        if not include_empty and repo.get("size", 0) == 0:
            continue

        filtered.append(repo)

    return filtered


def categorize_repository(repo, config):
    """Determine the category of a repository."""

    categories = config.get("categories", {})

    language = repo.get("language")
    topics = set(repo.get("topics", []))

    for category, rules in categories.items():

        category_languages = set(
            rules.get("languages", [])
        )

        category_topics = {
            topic.lower()
            for topic in rules.get("topics", [])
        }

        language_match = language in category_languages

        topic_match = bool(
            topics.intersection(category_topics)
        )

        if language_match or topic_match:
            return category

    return config.get(
        "default_category",
        "Other Projects"
    )


def sort_repositories(repositories, config):
    """Sort repositories based on configuration."""

    sort_by = config.get("sort_by", "updated")
    sort_order = config.get("sort_order", "descending")

    sort_fields = {
        "updated": "updated_at",
        "created": "created_at",
        "stars": "stargazers_count",
        "name": "name"
    }

    field = sort_fields.get(sort_by, "updated_at")

    reverse = sort_order.lower() != "ascending"

    return sorted(
        repositories,
        key=lambda repo: (
            repo.get(field) or ""
        ),
        reverse=reverse
    )


def format_date(date_string):
    """Convert GitHub timestamps into readable dates."""

    if not date_string:
        return "Unknown"

    try:
        date = datetime.fromisoformat(
            date_string.replace("Z", "+00:00")
        )

        return date.strftime("%b %Y")

    except ValueError:
        return "Unknown"


def clean_markdown(text):
    """Prevent repository descriptions from breaking Markdown."""

    if not text:
        return ""

    return (
        str(text)
        .replace("\r", " ")
        .replace("\n", " ")
        .replace("|", "\\|")
        .strip()
    )


def generate_repository_entry(repo, config):
    """Generate a minimal Markdown entry for a repository."""

    name = clean_markdown(repo["name"])
    url = repo["html_url"]

    project_link = f"### [{name}]({url})"

    display = config.get("display", {})

    if display.get("show_last_updated", True):
        updated = format_date(repo.get("updated_at"))
        project_link += f" | <sub><i>Updated: {updated}</i></sub>"

    return project_link


def generate_portfolio(repositories, config):
    """Generate a simple, flat project listing."""

    max_projects = config.get("max_projects", 0)

    if max_projects > 0:
        repositories = repositories[:max_projects]

    sections = [
        "## 🚀 My Projects",
        ""
    ]

    for repo in repositories:
        sections.append(
            generate_repository_entry(repo, config)
        )
        sections.append("")

    sections.append(
        f"<sub><i>Last automatically updated: "
        f"{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}</i></sub>"
    )

    return "\n".join(sections)


def update_readme(generated_content):
    """Replace only the generated section of README.md."""

    if not README_FILE.exists():
        raise FileNotFoundError(
            "README.md does not exist."
        )

    readme = README_FILE.read_text(encoding="utf-8")

    if START_MARKER not in readme:
        raise ValueError(
            f"Missing marker: {START_MARKER}"
        )

    if END_MARKER not in readme:
        raise ValueError(
            f"Missing marker: {END_MARKER}"
        )

    start = readme.index(START_MARKER) + len(START_MARKER)
    end = readme.index(END_MARKER)

    if start >= end:
        raise ValueError(
            "README markers are incorrectly ordered."
        )

    updated_readme = (
        readme[:start]
        + "\n\n"
        + generated_content
        + "\n\n"
        + readme[end:]
    )

    if updated_readme != readme:
        README_FILE.write_text(
            updated_readme,
            encoding="utf-8"
        )
        print("README.md updated successfully.")

    else:
        print("README.md is already up to date.")


def main():
    print("Starting GitHub Portfolio Generator...")

    config = load_config()
    username = config["username"]

    repositories = fetch_repositories(username)

    repositories = filter_repositories(
        repositories,
        config
    )

    repositories = sort_repositories(
        repositories,
        config
    )

    print(
        f"Generating portfolio for "
        f"{len(repositories)} repositories."
    )

    generated_content = generate_portfolio(
        repositories,
        config
    )

    update_readme(generated_content)

    print("Portfolio generation completed.")


if __name__ == "__main__":

    try:
        main()

    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
