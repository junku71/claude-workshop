#!/usr/bin/env python3
"""
Deterministic project analyzer for the readmegen skill.

Extracts three kinds of facts Claude would otherwise have to gather with many
separate tool calls: a pruned directory tree, tech-stack marker files, and a
summary of the Git history (recent commits + contributors). It does NOT try
to explain what the project *does* -- that requires reading actual source
files, which is left to Claude after seeing this output.

Usage:
    python analyze_repo.py <project_path> [--max-depth 3] [--max-entries 30]

Prints a single JSON object to stdout.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# On Windows, stdout redirected to a file inherits the console's codepage
# (often not UTF-8), which silently corrupts the box-drawing characters in
# the directory tree. Force UTF-8 regardless of platform or console state.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

IGNORE_DIRS = {
    ".git", "node_modules", "__pycache__", ".venv", "venv", "env",
    "dist", "build", "target", ".next", ".nuxt", "coverage",
    ".pytest_cache", ".idea", ".vscode", ".mypy_cache", ".tox",
    "vendor", ".gradle", "bin", "obj", ".cache", ".turbo",
}

TECH_MARKERS = {
    "package.json": "Node.js / JavaScript (or TypeScript)",
    "tsconfig.json": "TypeScript",
    "requirements.txt": "Python",
    "pyproject.toml": "Python",
    "Pipfile": "Python (Pipenv)",
    "Cargo.toml": "Rust",
    "go.mod": "Go",
    "pom.xml": "Java (Maven)",
    "build.gradle": "Java/Kotlin (Gradle)",
    "build.gradle.kts": "Kotlin (Gradle)",
    "Gemfile": "Ruby",
    "composer.json": "PHP",
    "Dockerfile": "Docker",
    "docker-compose.yml": "Docker Compose",
    "docker-compose.yaml": "Docker Compose",
}

LICENSE_NAMES = ["LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING"]
README_NAMES = ["README.md", "Readme.md", "readme.md", "README.rst", "README.txt"]

FRAMEWORK_DEP_HINTS = [
    "react", "next", "vue", "nuxt", "svelte", "angular", "express",
    "nestjs", "@nestjs/core", "fastify", "koa", "vite", "webpack",
    "django", "flask", "fastapi",
]


def run_git(args, cwd):
    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        if result.returncode != 0:
            return None
        return result.stdout.strip()
    except (subprocess.SubprocessError, FileNotFoundError):
        return None


def get_git_info(root: Path):
    is_repo = run_git(["rev-parse", "--is-inside-work-tree"], root) == "true"
    if not is_repo:
        return {"is_git_repo": False}

    total_commits_raw = run_git(["rev-list", "--count", "HEAD"], root)
    total_commits = int(total_commits_raw) if total_commits_raw and total_commits_raw.isdigit() else 0

    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], root)
    first_commit_date = run_git(
        ["log", "--reverse", "--pretty=format:%ad", "--date=short", "-n", "1"], root
    )
    last_commit_date = run_git(["log", "-1", "--pretty=format:%ad", "--date=short"], root)

    recent_log = run_git(
        ["log", "--pretty=format:%H|%an|%ad|%s", "--date=short", "-n", "20"], root
    )
    recent_commits = []
    if recent_log:
        for line in recent_log.split("\n"):
            parts = line.split("|", 3)
            if len(parts) == 4:
                recent_commits.append({
                    "hash": parts[0][:8],
                    "author": parts[1],
                    "date": parts[2],
                    "message": parts[3],
                })

    shortlog = run_git(["shortlog", "-sn", "--all"], root)
    contributors = []
    if shortlog:
        for line in shortlog.split("\n"):
            line = line.strip()
            if not line:
                continue
            count_str, _, name = line.partition("\t")
            count_str = count_str.strip()
            if count_str.isdigit():
                contributors.append({"name": name.strip(), "commit_count": int(count_str)})

    return {
        "is_git_repo": True,
        "branch": branch,
        "total_commits": total_commits,
        "first_commit_date": first_commit_date,
        "last_commit_date": last_commit_date,
        "recent_commits": recent_commits,
        "contributors": contributors,
    }


def build_tree(root: Path, max_depth: int, max_entries: int):
    lines = []

    def walk(dir_path: Path, prefix: str, depth: int):
        if depth > max_depth:
            return
        try:
            entries = sorted(
                [e for e in dir_path.iterdir() if e.name not in IGNORE_DIRS and not e.name.startswith(".egg-info")],
                key=lambda e: (e.is_file(), e.name.lower()),
            )
        except PermissionError:
            return

        shown = entries[:max_entries]
        hidden_count = len(entries) - len(shown)

        for i, entry in enumerate(shown):
            is_last = (i == len(shown) - 1) and hidden_count == 0
            connector = "└── " if is_last else "├── "
            suffix = "/" if entry.is_dir() else ""
            lines.append(f"{prefix}{connector}{entry.name}{suffix}")
            if entry.is_dir():
                extension = "    " if is_last else "│   "
                walk(entry, prefix + extension, depth + 1)

        if hidden_count > 0:
            lines.append(f"{prefix}└── ... ({hidden_count}개 항목 더 있음)")

    lines.append(f"{root.name}/")
    walk(root, "", 1)
    return "\n".join(lines)


def detect_tech_stack(root: Path):
    found = {}
    for marker, label in TECH_MARKERS.items():
        if (root / marker).exists():
            found[marker] = label
    if (root / ".github" / "workflows").is_dir():
        found[".github/workflows"] = "GitHub Actions CI"
    return found


def detect_package_json_deps(root: Path):
    pkg_path = root / "package.json"
    if not pkg_path.exists():
        return None
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None

    all_deps = {}
    all_deps.update(data.get("dependencies", {}))
    all_deps.update(data.get("devDependencies", {}))

    frameworks = [dep for dep in all_deps if dep in FRAMEWORK_DEP_HINTS]
    return {
        "name": data.get("name"),
        "description": data.get("description"),
        "version": data.get("version"),
        "scripts": data.get("scripts", {}),
        "dependency_count": len(all_deps),
        "notable_frameworks": frameworks,
    }


def find_existing_file(root: Path, names):
    for name in names:
        if (root / name).exists():
            return name
    return None


def main():
    parser = argparse.ArgumentParser(description="Analyze a project's structure and Git history for readmegen.")
    parser.add_argument("project_path", help="Path to the project root")
    parser.add_argument("--max-depth", type=int, default=3, help="Max directory tree depth (default 3)")
    parser.add_argument("--max-entries", type=int, default=30, help="Max entries listed per directory (default 30)")
    args = parser.parse_args()

    root = Path(args.project_path).resolve()
    if not root.is_dir():
        print(json.dumps({"error": f"Not a directory: {root}"}))
        return

    result = {
        "project_root": str(root),
        "project_name": root.name,
        "existing_readme": find_existing_file(root, README_NAMES),
        "license_file": find_existing_file(root, LICENSE_NAMES),
        "tech_stack_markers": detect_tech_stack(root),
        "package_json": detect_package_json_deps(root),
        "directory_tree": build_tree(root, args.max_depth, args.max_entries),
        "git": get_git_info(root),
    }

    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
