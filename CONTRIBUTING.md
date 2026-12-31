# Contributing

We welcome all contributors to help AutoBangumi better solve the problems everyone runs into.

This guide shows you how to contribute features and fixes to AutoBangumi. Take a few minutes to read it before opening a Pull Request.

What does this document cover?

- [Roadmap](#roadmap)
  - [Request for Comments](#request-for-comments)
- [Git Branch Management](#git-branch-management)
  - [Version Numbers](#version-numbers)
  - [Develop on Branches, Release from Main](#develop-on-branches-release-from-main)
  - [Branch Lifecycle](#branch-lifecycle)
  - [Git Workflow Overview](#git-workflow-overview)
- [Pull Request](#pull-request)
- [Releases](#releases)


## Roadmap

The AutoBangumi team uses a [GitHub Project](https://github.com/EstrellaXD/Auto_Bangumi/projects?query=is%3Aopen) board to manage planned development, issues being fixed, and their progress.

This helps you understand
- what the team is working on
- what matches the direction you want to contribute to, so you can join the implementation and improvement directly
- what is already in progress, so you avoid duplicating work

In the [Project](https://github.com/EstrellaXD/Auto_Bangumi/projects?query=is%3Aopen) you will see, besides the usual `[Feature Request]`, `[BUG]` and some small improvements, another category: **`[RFC]`**.

### Request for Comments

> You can find the existing [AutoBangumi RFCs](https://github.com/EstrellaXD/Auto_Bangumi/issues?q=is%3Aissue+label%3ARFC) in the issues through the `RFC` label

For small improvements or bug fixes, feel free to adjust the code and open a Pull Request directly. Just skim the [Git Branch Management](#git-branch-management) section so you base your fix on the right version branch, and see the [Pull Request](#pull-request) section to learn how PRs get merged.

<br/>

If you plan a **larger** feature or refactor, with a wide scope touching many areas, please first write a short RFC through [Issue: Feature proposal](https://github.com/EstrellaXD/Auto_Bangumi/issues/new?assignees=&labels=RFC&projects=&template=rfc.yml&title=%5BRFC%5D%3A+) that outlines "how you plan to do it", to seek discussion and consensus among developers.

Some approaches may be things the team has already discussed and decided against, and this step saves you from wasting a lot of effort.

> If you only want to discuss whether to add or improve a feature, rather than "how to implement it", use -> [Issue: Feature request](https://github.com/EstrellaXD/Auto_Bangumi/issues/new?labels=feature+request&template=feature_request.yml&title=%5BFeature+Request%5D+)


<br/>

A [proposal (RFC)](https://github.com/EstrellaXD/Auto_Bangumi/issues?q=is%3Aissue+is%3Aopen+label%3ARFC) is **"a document for developers to review the technical design/approach before a feature or refactor is developed"**.

Its purpose is to let collaborating developers clearly know "what will be done" and "how exactly", and to let all developers take part in the discussion openly and transparently,

so that the impact (overlooked considerations, backward compatibility, conflicts with existing features) can be assessed and discussed.

A proposal therefore focuses on describing the **approach, design and steps** for solving the problem.


## Git Branch Management

### Version Numbers

Git branches in AutoBangumi are closely tied to the release versioning rules, so the version scheme comes first.

AutoBangumi version numbers follow [Semantic Versioning (SemVer)](https://semver.org/),

using the three-part `<Major>.<Minor>.<Patch>` format. Each part is bumped as follows:

- **Major**: major update, likely with incompatible configuration/API changes
- **Minor**: backward-compatible new features
- **Patch**: backward-compatible bug fixes / small improvements

### Develop on Branches, Release from Main

AutoBangumi follows a "develop on branches, release from main" model.

The [**`main`**](https://github.com/EstrellaXD/Auto_Bangumi/commits/main) branch is the stable **"trunk branch"**. It is used only for releases, not for developing new features or fixes directly.

Each Minor version has a corresponding **"development branch"** for developing new features and for maintenance fixes after release.

Development branches are named `<Major>.<Minor>-dev`, such as `3.1-dev`, `3.0-dev`, `2.6-dev`. You can find them under [All Branches](https://github.com/EstrellaXD/Auto_Bangumi/branches/all?query=-dev).


### Branch Lifecycle

When a Minor development branch (take `3.1-dev`) has completed its new features and is merged into main for the **first time**,
- the Minor version is released (e.g. `3.1.0`)
- the **next** Minor development branch (`3.2-dev`) is created at the same time, for the next version's new features
  - and the **previous** version's development branch (`3.0-dev`) is archived and no longer maintained
- and this Minor branch (`3.1-dev`) enters maintenance: no more new features/refactors, only bug fixes
  - after a bug fix lands on a Minor branch in maintenance (`3.1-dev`), it is merged into main again and a `Patch` version is released

So, when choosing a Git branch for a contribution:
- to "fix a bug", base your work on the Minor branch of the **currently released version** and open the PR against that branch
- to "add a new feature/refactor", base your work on the Minor branch of the **next, unreleased version** and open the PR against that branch

> The "currently released version" is the latest version on the [[Releases page]](https://github.com/EstrellaXD/Auto_Bangumi/releases), which is also the latest version in the [[GitHub Container Registry]](https://github.com/EstrellaXD/Auto_Bangumi/pkgs/container/auto_bangumi)


### Git Workflow Overview

> The commit timeline in the diagram runs from left to right --->

```mermaid
%%{init: {'theme': 'base', 'gitGraph': {'showCommitLabel': true}}}%%

gitGraph:
  checkout main
  commit id: "."
  branch 3.0-dev
  commit id: "feat 1"
  commit id: "feat 2"
  commit id: "feat 3"

  checkout main
  merge 3.0-dev tag: "3.0.9"
  commit id: ".."

  branch 3.1-dev
  commit id: "feat 4"

  checkout 3.0-dev
  commit id: "PR merge (fix)"
  checkout main
  merge 3.0-dev tag: "3.0.10"

  checkout 3.1-dev
  commit id: "feat 5"
  commit id: "feat 6"

  checkout main
  merge 3.1-dev tag: "3.1.0"
  commit id: "..."

  branch 3.2-dev
  commit id: "feat 7"
  commit id: "feat 8"

  checkout 3.1-dev
  commit id: "PR merge (fix) "
  checkout main
  merge 3.1-dev tag: "3.1.1"

  checkout 3.2-dev
  commit id: "PR merge (feat)"
```


## Pull Request

Make sure you have picked the right PR target branch according to the Git Branch Management section above:
> - to "fix a bug", open the PR against the Minor maintenance branch of the **currently released version**
> - to "add a new feature/refactor", open the PR against the Minor development branch of the **next version**

<br/>

- A PR should address one thing only and should not include unrelated changes.

  Split different matters into separate PRs, so the team can focus on one problem per review.

- In the PR title and description, briefly explain the change, including the reason and intent.

  If there is a related issue or RFC, link it in the PR description,

  which helps the team understand the context quickly during code review.

- Make sure `Allow edits from maintainers` is checked. This lets us make small edits/refactors directly and saves a lot of time.

- Make sure unit tests and code style lint pass locally; GitHub CI checks them on the PR too
  - for bug fixes and new features, the team will usually also ask you to add unit test coverage for the change


The team will review contributors' PRs as soon as they have time, then discuss or approve the merge.

## Releases

Releases are currently packaged and published automatically after the team manually merges a specific release PR.

Bug fix PRs are usually released soon after merging, typically within a week.

New feature releases take longer and vary; you can follow development progress on our [GitHub Project](https://github.com/EstrellaXD/Auto_Bangumi/projects?query=is%3Aopen) board. A version is released once all its planned features are complete.

## Contributing to Documentation

To contribute to the documentation, please note:

- Use a `docs-update` branch and make your changes on it.
- Make sure your PR title and description include the purpose and intent of your change.

Write documentation in clear, formal language, follow Markdown syntax, and for Chinese text follow the [Chinese Copywriting Guidelines](https://github.com/sparanoid/chinese-copywriting-guidelines).
