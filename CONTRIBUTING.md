# Contributing to Kinoswap

Kinoswap is open source under the [AGPL-3.0](LICENSE). Every improvement shared here makes the tool better for everyone,
so please send yours back, however small.

## What the licence asks of you

- **Sharing a changed version** (a fork, a download, a packaged app): publish its complete source code under AGPL-3.0,
  keep the copyright and licence notices, and say what you changed.
- **Running a changed version as an online service** for other people: offer those users its complete source code.
- **Changes you only use yourself** don't have to be published. We'd still love to have them.

## How to send a change

1. Fork the repository and make a branch.
2. Keep the change focused: one fix or feature per pull request.
3. Test it on your machine: run `./kinoswap`, do a short swap and say in the pull request what you tested and on which computer.
4. Sign off every commit with `git commit -s`. This adds a `Signed-off-by:` line, which means you agree to the
   [Developer Certificate of Origin](https://developercertificate.org): you wrote the change, or have the right to
   submit it, under the project's licence. A check on each pull request looks for it.
5. Open a pull request that says what it changes and why. Screenshots help for anything visible.

By opening a pull request you agree that your contribution is published under AGPL-3.0, the project's licence.

Questions and ideas are welcome in [Discussions](https://github.com/yahya-iyaseh/kinoswap/discussions).
Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).

## Good first contributions

- Testing on Linux (NVIDIA) and Windows (WSL), with notes on what broke.
- Speed numbers from other Macs (chip, memory, model, clip length, time per step).
- New models for the catalog in `models.py` (Hugging Face revision, sha256 and licence).
- Translations of the interface.
- Bug reports with the steps, your computer and the end of `logs/comfyui.log`.

## Ground rules

Kinoswap is for editing objects in footage you have the right to edit. Contributions that remove the
AI-generated marking (C2PA Content Credentials), the responsibility notice, or that are built to impersonate
real people without consent won't be accepted.
