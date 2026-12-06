# Git workflow

## Protected `main` (GitHub > Settings > Branches > Add rule for `main`)
- [ ] Require a pull request before merging; required approvals: 1
- [ ] Dismiss stale approvals; require conversation resolution
- [ ] Require status checks: `test`, `docker (*)`, `manifests` (workflow `pr-checks`); require branch up to date
- [ ] Include administrators; block force pushes and deletions

## Conventional commits
`feat(verdict): add sensitivity check` / `fix(kb): dedupe by url` / `chore(ci): pin trivy` / `docs:` / `test:` / `refactor:`. Branches: `feat/<module>-<topic>`.

## Intentional merge-conflict PR (screenshot)
```bash
git switch -c conflict/a main && echo "A" >> docs/CONFLICT_DEMO.md && git add . && git commit -m "docs: demo A" && git push -u origin HEAD
git switch -c conflict/b main && echo "B" >> docs/CONFLICT_DEMO.md && git add . && git commit -m "docs: demo B" && git push -u origin HEAD
# open both PRs, merge A, then PR B shows "This branch has conflicts"; screenshot, resolve locally:
git switch conflict/b && git merge main   # fix markers, commit, push -> screenshot resolved PR
```

## Green and failing runs
- **Actions green:** open any PR with a normal change. **Failing:** branch `ci/fail-demo`, add `def test_fail(): assert False` in any `services/*/tests/`, push, open PR; screenshot red check; revert.
- **Jenkins green:** push a commit on the watched branch (pollSCM ~2 min) or Build Now. **Failing:** same failing test on a throwaway branch; deploy stages are skipped. See `jenkins/README.md`.
