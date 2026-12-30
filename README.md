# obsidian-tools

`obsidian-tools` provides two Python commands. One initializes an Obsidian
vault's directory structure. The other updates the table of contents in a
single note. Both support `--dry-run`.

## Features

### Vault initializer

- Creates the repository's standard notes, templates, attachments, archive,
  and sandbox directories.
- Adds a zero-byte `.gitkeep` file to every empty subdirectory below `notes/`,
  including empty custom subdirectories found at runtime, and to the empty
  `attachments/notes/profiles/hinge/` directory.
- Supports a side-effect-free `--dry-run` preview.
- Validates planned paths and observable access before creating anything.
- Accepts an explicit vault root on Windows, Linux, and macOS.
- Reports directory and `.gitkeep` outcomes separately.

### Table of contents updater

- Processes one UTF-8 note with the YAML boolean `toc: true`.
- Links to level 2 and 3 headings using Obsidian wikilinks.
- Preserves the YAML and all content outside the table of contents.

## Requirements

Both commands require Python 3.10 or later. The initializer uses only the
standard library. The table of contents updater also requires PyYAML and
BitDownToc (Windows executable `bitdowntoc_windows.exe`). See the
[setup and usage guide in French](scripts/update-obsidian-toc.md).

## Usage

### Initialize a vault

Run the tool from the repository root and provide the target vault explicitly:

```bash
python scripts/initialize-obsidian-vault-structure.py \
  --root /path/to/Obsidian
```

Preview the same operation without creating directories:

```bash
python scripts/initialize-obsidian-vault-structure.py \
  --dry-run \
  --root /path/to/Obsidian
```

Use `--help` to display every supported option:

```bash
python scripts/initialize-obsidian-vault-structure.py --help
```

When `--root` is omitted, the default is `G:\Mon Drive\obsidian-vault` on
Windows and `~/Obsidian` on other platforms.

The `--root` and `-r` options require a path, not another option. For a path
starting with a hyphen, use `--root=-name` or `--root ./-name`.

Simulation and execution share the same preflight checks. Files blocking
directory paths, invalid `.gitkeep` entries, inaccessible note directories,
and directory links in managed paths or their ancestors cause an error before
any creation. Missing ancestors of the selected root are included in the
preview and created when needed. Directory counts cover the vault root and
the declared structure, excluding ancestors outside the vault.

Access checks do not create probe files and cannot guarantee that a later
write will succeed. Permissions, concurrent changes, or disk failures may
still interrupt execution. Such errors report that initialization may be
partial; created entries are not rolled back. A complete vault needs no write
access when nothing needs to be created. Exit codes are `0` for success, `1`
for filesystem or initialization errors, and `2` for invalid arguments.

### Update a note's table of contents

Set `toc: true` in the note's YAML front matter. Put `[TOC]` on its own
line before the first section to include.

With BitDownToc on your `PATH`, run this preview from the root of
`obsidian-tools` in PowerShell. Replace `Ma note.md` with the path to your
note relative to the vault root. Keep the quotes around the full path
because it contains spaces.

```powershell
python scripts/update-obsidian-toc.py --dry-run "G:\Mon Drive\obsidian-vault\Ma note.md"
```

Review the diff, then omit `--dry-run` to apply it. Keep the generated
comments for future updates. To select a specific executable, pass
`--bitdowntoc-path PATH`. An invalid explicit path stops the command.

## Directory structure

The initializer uses a fixed set of 130 directories below the vault root.
Its `notes/` branch is:

```text
notes/
|-- inbox/
|-- goals/
|-- gtd/
|   |-- inbox/
|   |-- reference/
|   |   `-- samples/
|   `-- weekly-schedules/
|-- health/
|   |-- medical/
|   |-- nutrition/
|   `-- training/
|-- tasks/
|   |-- daily/
|   |-- backlogs/
|   `-- recurring/
|-- recipes/
|-- sexuality/
|   |-- consent-and-safety/
|   |-- relationships/
|   |-- practices/
|   |   `-- kink/
|   |       `-- bdsm/
|   |-- equipment/
|   |-- places/
|   |-- events/
|   |-- communities/
|   `-- resources/
|-- tattoo/
|   `-- inktober/
|-- profiles/
|-- books/
|   `-- specifications/
|-- fintech/
|-- general-knowledge/
|-- work/
|   `-- datalog/
|       `-- clients/
|           |-- agache/
|           |-- airbus/
|           `-- motherson/
|-- ai/
|   `-- chatgpt/
|-- code/
|   |-- python/
|   |-- powershell/
|   |-- bash/
|   `-- sql/
|-- devtools/
|   |-- codex/
|   |-- claude/
|   |-- git/
|   |-- github/
|   |   `-- repositories/
|   |-- docker/
|   `-- vscode/
|-- terminal/
|   |-- tmux/
|   `-- psmux/
|-- system/
|   `-- windows/
|       `-- wsl/
|-- obsidian/
|-- projects/
|   `-- prompts-source-control/
|-- watchlists/
`-- hobbies/
    |-- card-games/
    |   `-- magic-the-gathering/
    |-- gaming/
    |   `-- marvel-strike-force/
    |-- graffiti/
    `-- wargaming/
        |-- age-of-sigmar/
        |-- miniature-painting/
        |-- the-old-world/
        |-- warhammer/
        `-- warhammer40k/
            |-- v01/
            `-- v11/
```

The `notes/ai/` directory covers AI outside programming and development;
`notes/ai/chatgpt/` holds notes on ChatGPT usage within that scope.
The `notes/devtools/` directory covers tools primarily used in development.
The `notes/terminal/` directory covers terminals, command entry, and CLI tools,
including tmux and psmux.
The `notes/system/` directory covers operating systems. The
`notes/system/windows/` directory holds Windows notes, references, and
procedures, with a `wsl/` subdirectory for Windows Subsystem for Linux.
The `notes/tattoo/` directory covers tattoo notes; `notes/tattoo/inktober/`
holds annual Inktober drawing lists.

The `notes/sexuality/` branch groups notes on sexuality, kink, and BDSM
by subject. For example, venue comparisons belong in `places/` and notes
on BDSM practices belong in `practices/kink/bdsm/`. The initializer creates
these directories only under `notes/`.

It also creates the top-level `templates/`, `attachments/`, `archive/`, and
`sandbox/` directories. Shared templates go in `templates/common/`.
The initializer creates the declared categories under `templates/notes/`
independently of the `notes/` tree. For example, it creates
`templates/notes/restaurants/` even when `notes/restaurants/` is absent.
The tool also creates `archive/tasks/` and `archive/goals/`.
The attachment tree includes `attachments/archive/` and directories for
Docker, health, wargaming, and Hinge. See the
[complete directory guide](scripts/README.md).

Empty subdirectories below `notes/` and the empty
`attachments/notes/profiles/hinge/` directory receive a zero-byte `.gitkeep`.
Within `attachments/`, this rule applies only to Hinge. The initializer
preserves existing files, including legacy markers in `notes/system/windows/`
and `notes/work/datalog/`.
A `.gitkeep` that is a directory, link, or other non-regular entry is rejected.
The initializer rejects directory links and Windows reparse points in the root,
its ancestors, or managed directories. It skips linked custom note directories.
The snapshot excludes `.git/`, `.githooks/`, `.github/`, and `.obsidian/`.

A new vault contains 131 directories including its root and 55 empty
`.gitkeep` files, one in each of the 54 leaf directories under `notes/` and
one in Hinge. Initialization creates directories and these placeholders.
Notes, template content, attachment files, and vault settings are outside the
snapshot.

Review the `--dry-run` output before using the default structure with an
existing vault.

The `notes/gtd/` directory is intended for GTD sorting files. Create
`next-actions.md`, `waiting-for.md`, `someday.md`, and `weekly-review.md`
manually in this directory; the tool does not create these Markdown files.

## Contributing

This is a personal repository. Contributions are reviewed on a case-by-case
basis. See [CONTRIBUTING.md](CONTRIBUTING.md) for repository checks and commit
requirements.

## License

This project is licensed under the [MIT License](LICENSE).
