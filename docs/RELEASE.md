# Release Procedure

1. Finish development on a clean branch and review the diff.
2. Run `uv lock --check`, `uv run pytest`, `uv run ruff check .`, and `uv run mypy src`.
3. Run `uv build` and inspect the wheel file list.
4. Run `uv run python scripts/release_check.py` for secret, private-artifact, license, and clean-tree checks.
5. Review `docs/SECURITY.md` and `THIRD_PARTY_NOTICES.md`.
6. Validate every command in `docs/GETTING_STARTED.md` on the clean release copy.
7. Create the release copy from tracked files only; never copy the working directory wholesale.
8. Tag and publish only after the repository license has been selected and included.

The release checker deliberately blocks publication when `LICENSE` is absent. Choosing the project's outbound license is an owner decision rather than an implementation detail.
