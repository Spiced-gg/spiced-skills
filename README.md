# spiced-skills

An [Agent Skill](https://agentskills.io) that teaches a coding agent how to build
a browser game for [spiced.gg](https://spiced.gg/developers): what a build is, what
gets an upload rejected, and how to use the SDK for saves, leaderboards,
achievements, items, remote config, events and player identity.

It works with any engine that exports to HTML5, and with any agent that reads the
Agent Skills format.

## Install

With the [skills CLI](https://skills.sh), from your game's project folder:

```sh
npx skills add Spiced-gg/spiced-skills
```

Or by hand: copy `skills/spiced-gg/` into the skills folder your agent reads.

Then ask your agent to build, package or upload your game for spiced.gg.

## What is in it

| Path | What it is |
| --- | --- |
| `skills/spiced-gg/SKILL.md` | The build contract, the rejection traps and a pre-upload checklist. |
| `skills/spiced-gg/references/` | One file per feature, loaded only when the agent needs it. |
| `skills/spiced-gg/scripts/check_build.py` | A build checker for the documented upload rules. |

## Checking a build

```sh
python3 skills/spiced-gg/scripts/check_build.py <folder-or-zip> [--json]
```

It checks an exported build or the zip you will upload against the rules in
`SKILL.md` that can be checked mechanically, and lists the ones it cannot. Python
3.8 or later, standard library only. It reads files and nothing else: no writes,
no network. Exit code 0 means it found no problem, 1 means the upload would be
refused, 2 means it did not run. The platform's own checks at upload are what count.

## Where it comes from

Everything under `skills/` is generated from the same source as the
[spiced.gg developer docs](https://spiced.gg/developers/docs), and republished
whenever the platform is released. The limits it states are the ones the platform
enforces.

Do not edit `skills/` by hand: the next release overwrites it. If something is
wrong or unclear, open an issue here.

An installed skill is a copy. If it is old, install it again, or check the
[developer docs](https://spiced.gg/developers/docs), which are always current.

## Godot

Building with Godot 4? The free
[spiced-godot-kit](https://github.com/Spiced-gg/spiced-godot-kit) has a web shell,
an export plugin, an example project, a local test server and a packer.

## Licence

MIT, see `LICENSE`. "Spiced", "spiced.gg", Spicy and their logos are not covered
by this licence.
