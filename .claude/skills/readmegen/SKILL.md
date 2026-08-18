---
name: readmegen
description: Analyzes a project's directory structure, tech stack, and Git commit history to write or refresh its README.md in Korean. Use this skill whenever the user asks to write, generate, update, or improve a README — phrases like "README 작성해줘", "README 만들어줘", "리드미 정리해줘", "프로젝트 문서화해줘", or "이 프로젝트 설명 문서 하나 만들어줘" should all trigger it, even without the word "README". Also trigger when the user wants an existing README brought up to date with recent commits or new features, or wants a project overview document generated from the codebase itself rather than written from scratch by hand.
---

# README Generator (readmegen)

Writes a project's `README.md` by combining two kinds of evidence: what the
project *is* (directory layout, tech-stack marker files, key source files)
and what has *changed recently* (Git history). The output is always written
in Korean, matching how this skill's owner reads documentation.

The core idea: don't guess at a project's purpose from its file structure
alone, and don't just summarize commit messages either. Do both, then read
enough actual source to ground the description in what the code really does.

## Workflow

### 1. Find the project root

Default to the current working directory unless the user names another path.
If it's ambiguous (e.g. a monorepo with multiple sub-projects), ask which
root the README is for.

### 2. Run the analyzer script

```
python scripts/analyze_repo.py <project_path>
```

This does the deterministic, tedious part in one pass instead of many
separate `ls`/`git log` tool calls: a pruned directory tree (noise
directories like `node_modules`, `.git`, `venv`, `dist` are already
filtered out), which tech-stack marker files exist (`package.json`,
`pyproject.toml`, `Cargo.toml`, `go.mod`, `Dockerfile`, etc.), parsed
`package.json` fields when present, and a Git summary: total commit count,
first/last commit dates, current branch, the last 20 commits, and a
contributor list with commit counts. Pass `--max-depth` or `--max-entries`
if the default tree (depth 3, 30 entries per directory) is too shallow or
too noisy for a given project.

If the target isn't a Git repository, `git` fields will say so — that's
fine, just skip the Git-derived sections of the README (see below).

### 3. Read enough source to understand the project's actual purpose

The script tells you *what the project is built with* and *what changed*,
but not *what it does*. Before writing a word of the README, open a handful
of the most telling files yourself — the entry point, main config, an
existing README fragment, a `docs/` folder if one exists. A README that only
restates `package.json`'s `description` field or paraphrases commit
messages reads as generic; a couple of minutes actually reading the code
is what makes the result feel like it was written by someone who understands
the project.

### 4. Handle an existing README carefully

If `existing_readme` is set, don't silently overwrite it. Read it, note
anything valuable that isn't derivable from the current code or Git history
(deployment notes, a badge, a design rationale, links to external docs),
and show the user a short plan — what sections you'll add, update, or
carry over — before writing. Only proceed once they confirm. This matters
because a hand-written README often encodes decisions and context that no
amount of static analysis will recover if it gets clobbered.

If there's no existing README, you can move straight to drafting.

### 5. Draft the README in Korean

Use the section template below as a starting point, not a rigid mold —
adapt it to what the evidence actually supports. A two-person weekend
project doesn't need a "기여자" section with the same weight as a
20-contributor repo, and a project with only three uninformative commits
("wip", "fix", "update") shouldn't have a padded-out "최근 업데이트" section
built on nothing.

### 6. Write the file and report back

After writing `README.md`, briefly tell the user what you generated and
flag any inferences you made that they should double check — e.g. "커밋
메시지를 바탕으로 주요 기능 목록을 추정했습니다. 실제 기능과 다르면 알려주세요."
This gives them an easy way to catch a wrong guess without having to reread
the whole file line by line.

## Section template

Adapt freely, but this is a solid default shape for most projects:

```markdown
# [프로젝트 이름]

[한두 문단의 프로젝트 소개 — 무엇을 하는 프로젝트이고 왜 만들어졌는지]

## 주요 기능

- [코드와 최근 커밋에서 실제로 확인되는 기능들]

## 기술 스택

- [감지된 언어/프레임워크/도구]

## 설치 방법

[감지된 패키지 매니저/런타임에 맞는 설치 명령]

## 사용법

[실행 명령, 대표적인 사용 예시]

## 프로젝트 구조

[analyze_repo.py가 만든 트리를 다듬어서 핵심 디렉토리 위주로 설명]

## 최근 업데이트

[Git 로그 기반, 의미 있는 변경 사항 위주로 요약 — 커밋이 너무 적거나 메시지가
부실하면 이 섹션은 생략하거나 짧게 유지]

## 기여자

[git shortlog 기반 — 기여자가 1명뿐이면 생략 가능]

## 라이선스

[license_file이 감지되면 해당 라이선스명 언급, 없으면 생략]
```

Drop sections that the evidence doesn't support rather than filling them
with filler text — an honest, shorter README beats a padded template.

## Things to watch for

- **Don't invent features.** Only list functionality you can point to in
  the code or in a commit message. If you're inferring something from a
  file name alone (e.g. `src/payments/` implies a payments feature), say so
  is fine, but don't state it as settled fact if you haven't actually opened
  the file.
- **Thin Git history is a signal, not a failure.** A brand-new project with
  two commits doesn't need a "최근 업데이트" section — just skip it instead
  of stretching two lines into a paragraph.
- **Large monorepos need a higher-level tree.** If `directory_tree` is
  dominated by one sub-project's internals, consider rerunning the analyzer
  scoped to a more specific subdirectory, or hand-summarize the top-level
  layout instead of dumping the raw tree.
- **Preserve what only a human would know.** Deployment URLs, environment
  variable explanations, architecture-decision notes — carry these over
  from an existing README rather than dropping them because they're not
  derivable from the repo itself.
