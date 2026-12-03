---
name: commit-message
description: Draft a descriptive commit message from staged changes or explain the changes in an existing commit without changing Git state.
---

# Commit messages and explanations

Use the repository's recent plain, descriptive subject style unless the user asks for another
format. Treat the diff as evidence; do not invent a motivation, test result, or effect.

## Staged changes

When asked to draft a message for the next commit, inspect the staged diff, not the working-tree
diff. Use `git --no-pager diff --cached --stat` and
`git --no-pager diff --cached --no-ext-diff` from the repository root. Inspect relevant context
only when necessary, and distinguish it from the actual staged changes.

If nothing is staged, say so and do not draft a message from unstaged or untracked files. If a
binary, truncated, or otherwise unavailable diff prevents a reliable description, state the
limitation instead of guessing. Provide a concise subject and an optional body describing the
important changes. Avoid reproducing secrets or sensitive values in the response.

## Existing commit

When asked to explain a commit, resolve the user-supplied revision unambiguously to a commit
before inspecting it. Use `git rev-parse --verify --end-of-options <revision>^{commit}` and inspect
the resolved commit with `git --no-pager show --format=fuller --stat --patch --no-ext-diff -m
--first-parent <commit>`. Pass revisions safely as arguments, not as shell code. For a merge,
explain that the diff is relative to the first
parent; compare another parent only if requested. If the revision is missing, invalid, ambiguous,
or not available locally, report the problem rather than choosing a different commit.

Summarize what the commit actually changes; label any proposed replacement message as a suggestion,
not the existing message. Explain uncertainty and any unavailable or truncated diff.

## Safety

This skill only reads and proposes text. Never stage files, create or amend a commit, rewrite
history, push, or perform other Git mutations. The user decides whether and how to commit.
