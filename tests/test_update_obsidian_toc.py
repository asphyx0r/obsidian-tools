import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import product
from pathlib import Path
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update-obsidian-toc.py"
SPEC = importlib.util.spec_from_file_location("update_obsidian_toc", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Unable to load the Obsidian TOC updater.")
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

START = "<!-- TOC start (generated with https://github.com/derlin/bitdowntoc) -->"
END = "<!-- TOC end -->"
HEADER = "---\ntoc: true\n---\n"
HEADINGS = "\n\n## Installation\n\n### Windows\n"
NOTE = HEADER + "[TOC]" + HEADINGS
LINKS = "- [[#Installation]]\n  - [[#Windows]]"


def block(entries):
    return f"{START}\n\n{entries}\n\n{END}"


def generated(entries, status=0):
    return subprocess.CompletedProcess([], status, block(entries) + "\n", "")


class UpdateObsidianTocTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.cleanup_directory, directory)
        self.root = Path(directory.name).resolve()
        self.note = self.root / "Guide [été] 1.md"
        self.note.write_bytes(NOTE.encode())
        self.args = ["--bitdowntoc-path", sys.executable, str(self.note)]
        self.run_tool = self.patch(subprocess, "run")
        self.run_tool.return_value = generated(
            "- [Installation](#installation)\n  - [Windows](#windows)"
        )
        self.elevated = self.patch(MODULE, "is_elevated", return_value=False)

    @staticmethod
    def cleanup_directory(directory):
        # Windows can briefly report a non-empty directory after a file closes.
        deadline = time.monotonic() + 1
        while True:
            try:
                directory.cleanup()
                return
            except OSError as exc:
                if (
                    getattr(exc, "winerror", None) != 145
                    or time.monotonic() >= deadline
                ):
                    raise
                time.sleep(0.01)

    def patch(self, obj, name, **kwargs):
        patcher = patch.object(obj, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def cli(self, *args, status=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = MODULE.main(list(args))
        out, err = stdout.getvalue(), stderr.getvalue()
        self.assertEqual(code, status, (out, err))
        self.assertNotIn("Traceback", err)
        if status:
            self.assertTrue(err.strip())
        return out, err

    def snapshot(self):
        return (
            self.note.read_bytes(),
            self.note.stat().st_mtime_ns,
            set(self.root.iterdir()),
        )

    def test_help_version_and_priority_without_dependencies(self):
        self.elevated.return_value = True
        with (
            patch.dict(sys.modules, {"yaml": None}),
            patch.object(os, "environ", dict(os.environ, PATH="")),
        ):
            version, err = self.cli("--version")
            self.assertEqual(version, "update-obsidian-toc.py v0.1.0\n")
            self.assertEqual(err, "")
            help_text, err = self.cli("-h")
            self.assertEqual(err, "")
            for options in (
                ["--help"],
                ["--version", "--help"],
                ["--help", "--version"],
            ):
                self.assertEqual(self.cli(*options), (help_text, ""))
        self.run_tool.assert_not_called()
        self.assertTrue(help_text.startswith(version + "\nusage: "))
        self.assertNotIn("--force", help_text)
        lines = help_text.split("\noptions:\n")[1].splitlines()
        labels = [
            "-h, --help",
            "--version",
            "--dry-run",
            "-v, --verbose",
            "--bitdowntoc-path PATH",
        ]
        columns = []
        for line, label in zip(lines[:5], labels, strict=True):
            option, description = re.split(r" {2,}", line.strip(), maxsplit=1)
            self.assertEqual(option, label)
            columns.append(line.index(description))
        self.assertEqual(len(set(columns)), 1)
        self.assertIn("show this help message and exit", lines[0])
        self.assertIn("show version and exit", lines[1])

    def test_invalid_usage_never_runs_bitdowntoc(self):
        for args in (
            [],
            ["--bitdowntoc-path"],
            ["a", "b"],
            ["--bad"],
            ["--force", *self.args],
        ):
            with self.subTest(args=args):
                out, err = self.cli(*args, status=2)
                self.assertEqual(out, "")
                self.assertIn("-h", err)
        self.run_tool.assert_not_called()

    def test_binary_precedence_and_no_fallback_for_bad_explicit_path(self):
        binary = self.root / "bitdowntoc_windows.exe"
        binary.touch()
        with patch.object(os, "environ", dict(os.environ, PATH=str(self.root))):
            for path in (self.root, self.root / "missing.exe"):
                with self.subTest(path=path):
                    self.cli("--bitdowntoc-path", str(path), str(self.note), status=1)
            self.run_tool.assert_not_called()
            self.cli("--dry-run", *self.args)
            self.assertEqual(self.run_tool.call_args.args[0][0], sys.executable)
            self.cli("--dry-run", str(self.note))
            self.assertEqual(self.run_tool.call_args.args[0][0], str(binary))
        with patch.object(os, "environ", dict(os.environ, PATH="")):
            self.cli(str(self.note), status=1)
        self.assertEqual(self.run_tool.call_count, 2)

    def test_missing_note_and_directory_are_rejected(self):
        for path in (self.root / "missing.md", self.root):
            with self.subTest(path=path):
                self.cli(*self.args[:-1], str(path), status=1)
        self.run_tool.assert_not_called()

    def test_denied_access_blocks_before_yaml_even_in_preview(self):
        self.note.write_bytes(b"---\ntoc: false\n---\n")
        real_access = os.access
        for path, denied in (
            (Path(sys.executable).resolve(), os.R_OK),
            (self.note, os.W_OK),
        ):

            def access(candidate, mode):
                if Path(candidate).resolve() == path and mode & denied:
                    return False
                return real_access(candidate, mode)

            with (
                self.subTest(path=path),
                patch.object(os, "access", side_effect=access),
            ):
                self.cli(*self.args, status=1)
                self.cli("--dry-run", *self.args, status=1)
        self.run_tool.assert_not_called()

    def test_only_a_true_top_level_boolean_runs_bitdowntoc(self):
        for field in (
            "other: 1",
            "other:\n  toc: true",
            "# toc: true",
            "toc: false",
            "toc: null",
            "toc: 1",
            "toc: yes",
            "toc: on",
            "toc: tRuE",
            "toc: [true]",
            "description: |\n  toc: true",
            'toc: "true"',
            None,
        ):
            with self.subTest(field=field):
                header = f"---\n{field}\n---\n" if field else ""
                self.note.write_bytes((header + "toc: true\n[TOC]" + HEADINGS).encode())
                before = self.snapshot()
                self.cli(*self.args)
                self.assertEqual(self.snapshot(), before)
        self.run_tool.assert_not_called()
        for value in ("true", "True", "TRUE"):
            with self.subTest(value=value):
                self.note.write_bytes(NOTE.replace("true", value).encode())
                self.run_tool.reset_mock()
                self.cli("--dry-run", *self.args)
                self.run_tool.assert_called_once()

    def test_absent_dependency_and_invalid_yaml_stop_before_generation(self):
        with patch.dict(sys.modules, {"yaml": None}):
            _, err = self.cli(*self.args, status=1)
            self.assertIn("yaml", err.lower())
        for field in (
            "toc: [",
            "toc: !!python/object/apply:builtins.str []",
            "toc: false\ntoc: true",
            "toc: true\nx: 1\nx: 2",
        ):
            with self.subTest(field=field):
                self.note.write_bytes(NOTE.replace("toc: true", field).encode())
                before = self.snapshot()
                self.cli(*self.args, status=1)
                self.assertEqual(self.snapshot(), before)
        self.run_tool.assert_not_called()

    def test_preview_uses_stdin_only_and_creates_no_files(self):
        self.note.write_bytes(
            NOTE.replace("toc:", "title: Private note\ntoc:").encode()
        )
        before = self.snapshot()
        with (
            patch.object(tempfile, "mkstemp") as create,
            patch.object(tempfile, "NamedTemporaryFile") as temporary,
            patch.object(os, "replace") as replace,
        ):
            preview, err = self.cli("--dry-run", *self.args)
            for option in ("-v", "--verbose"):
                out, debug = self.cli("--dry-run", option, *self.args)
                self.assertEqual(preview, out)
                self.assertIn("DEBUG", debug)
                self.assertNotIn("Private note", debug)
            create.assert_not_called()
            temporary.assert_not_called()
            replace.assert_not_called()
        self.assertNotIn("DEBUG", err)
        self.assertNotIn("Private note", preview)
        self.assertIn("[[#Windows]]", preview)
        self.assertEqual(self.snapshot(), before)
        command = self.run_tool.call_args.args[0]
        options = self.run_tool.call_args.kwargs
        self.assertIsInstance(command, list)
        self.assertNotIn(str(self.note), command)
        self.assertNotIn("--inplace", command)
        self.assertIn("--toc-only", command)
        self.assertFalse(options.get("shell"))
        self.assertIn("[TOC]", options["input"])
        self.assertIn("## Installation", options["input"])
        self.assertIn("### Windows", options["input"])

    def test_generation_preserves_exterior_bytes_and_second_run_is_a_noop(self):
        prefix = HEADER + "# Guide\n\n## Avant\n\nDétail  \n\n"
        suffix = HEADINGS + "\n# Other\n#### Four\n##### Five\n###### Six\n"
        for bom, eol, final in product(
            (b"", b"\xef\xbb\xbf"), ("\n", "\r\n"), ("", "\n")
        ):
            with self.subTest(bom=bom, eol=eol, final=final):
                original = (prefix + "[TOC]" + suffix.rstrip() + final).replace(
                    "\n", eol
                )
                self.note.write_bytes(bom + original.encode())
                self.cli(*self.args)
                expected = original.replace("[TOC]", block(LINKS).replace("\n", eol))
                self.assertEqual(self.note.read_bytes(), bom + expected.encode())
                before = self.snapshot()
                with patch.object(os, "replace") as replace:
                    self.cli(*self.args)
                    replace.assert_not_called()
                self.assertEqual(self.snapshot(), before)

    def test_renamed_heading_replaces_only_previous_toc(self):
        old = NOTE.replace("[TOC]", block("- [[#Earlier]]"))
        self.note.write_bytes(old.encode())
        self.cli(*self.args)
        self.assertEqual(
            self.note.read_bytes(), NOTE.replace("[TOC]", block(LINKS)).encode()
        )

    def test_missing_placement_including_code_and_comments_warns_without_writing(self):
        for example in ("", "~~~md\n[TOC]\n~~~", "<!--\n[TOC]\n-->", "Use [TOC] here"):
            with self.subTest(example=example):
                self.note.write_bytes(NOTE.replace("[TOC]", example).encode())
                before = self.snapshot()
                self.run_tool.reset_mock()
                _, err = self.cli(*self.args)
                self.assertIn("warn", err.lower())
                self.run_tool.assert_called_once()
                self.assertEqual(self.snapshot(), before)

    def test_multiline_comments_and_code_are_not_toc_locations_or_headings(self):
        for opening, closing in (
            ("<!--", "-->"),
            ("%%", "%%"),
            ("~~~~md", "~~~~"),
            ("```", "```"),
        ):
            with self.subTest(opening=opening):
                sample = f"{opening}\n[TOC]\n## Example\n{END}\n{closing}\n"
                original = HEADER + sample + "[TOC]" + HEADINGS + sample
                self.note.write_bytes(original.encode())
                self.cli(*self.args)
                expected = HEADER + sample + block(LINKS) + HEADINGS + sample
                self.assertEqual(self.note.read_bytes(), expected.encode())

    def test_tab_indented_fence_keeps_the_example_toc_inside_code(self):
        for fence, indent in (("```", "\t"), ("~~~", " \t")):
            with self.subTest(fence=fence, indent=indent):
                sample = f"{fence}md\n{indent}{fence}\n[TOC]{HEADINGS}{fence}\n"
                self.note.write_bytes((HEADER + sample + HEADINGS).encode())
                before = self.snapshot()
                _, warning = self.cli(*self.args)
                self.assertEqual(self.snapshot(), before)
                self.assertIn("No [TOC] marker", warning)

    def test_list_fences_and_inline_backticks_do_not_mask_actual_headings(self):
        for prefix, columns in (("- ", 2), ("1. ", 3), ("-\t", 7)):
            with self.subTest(prefix=prefix):
                indent = " " * columns
                sample = (
                    f"{prefix}~~~md\n{indent}[TOC]\n{indent}## Example\n{indent}~~~\n"
                )
                original = HEADER + sample + "\n[TOC]\n```example```" + HEADINGS
                self.note.write_bytes(original.encode())
                self.cli(*self.args)
                expected = (
                    HEADER + sample + "\n" + block(LINKS) + "\n```example```" + HEADINGS
                )
                self.assertEqual(self.note.read_bytes(), expected.encode())

    def test_incomplete_or_multiple_placements_never_change_the_note(self):
        toc = block(LINKS)
        for marker in (START, END, "[TOC]\n[TOC]", f"{toc}\n[TOC]", f"{toc}\n{toc}"):
            with self.subTest(marker=marker):
                self.note.write_bytes(NOTE.replace("[TOC]", marker).encode())
                before = self.snapshot()
                self.cli(*self.args, status=1)
                self.assertEqual(self.snapshot(), before)

    def test_no_eligible_heading_restores_or_keeps_the_marker(self):
        self.run_tool.return_value = generated("")
        note = HEADER + "## Before\n\n[TOC]\n\n#### After"
        for placement in ("[TOC]", block(LINKS)):
            with self.subTest(placement=placement):
                self.note.write_bytes(note.replace("[TOC]", placement).encode())
                before = self.snapshot()
                _, warning = self.cli("--dry-run", *self.args)
                self.assertIn("warn", warning.lower())
                self.assertEqual(self.snapshot(), before)
                _, warning = self.cli(*self.args)
                self.assertIn("warn", warning.lower())
                self.assertEqual(self.note.read_bytes(), note.encode())

    def test_only_h3_and_formatted_titles_keep_the_original_headings(self):
        headings = (
            "\n### Installation de **Docker**\n### `Python`"
            "\n### [Guide](guide.md)\n### [[cible|alias]]"
        )
        self.note.write_bytes((HEADER + "[TOC]" + headings).encode())
        self.run_tool.return_value = generated(
            "- [Installation de Docker](#installation-de-docker)\n"
            "- [Python](#python)\n- [Guide](#guide)\n- [alias](#alias)"
        )
        self.cli(*self.args)
        links = (
            "  - [[#Installation de Docker]]\n"
            "  - [[#Python]]\n"
            "  - [[#Guide guide.md|Guide]]\n"
            "  - [[#cible alias|alias]]"
        )
        self.assertEqual(
            self.note.read_bytes(), (HEADER + block(links) + headings).encode()
        )

    def test_duplicate_subheadings_are_qualified_by_distinct_parents(self):
        headings = "\n## Windows\n### Setup\n## Linux\n### Setup"
        self.note.write_bytes((HEADER + "[TOC]" + headings).encode())
        self.run_tool.return_value = generated(
            "- [Windows](#windows)\n  - [Setup](#setup)\n"
            "- [Linux](#linux)\n  - [Setup](#setup-1)"
        )
        self.cli(*self.args)
        text = self.note.read_text(encoding="utf-8")
        for section in ("Windows", "Linux"):
            self.assertIn(f"[[#{section}#Setup|Setup]]", text)

    def test_ambiguous_subheadings_under_one_parent_block_the_whole_update(self):
        headings = "\n## Windows\n### Setup\n### Setup"
        self.note.write_bytes((HEADER + "[TOC]" + headings).encode())
        self.run_tool.return_value = generated(
            "- [Windows](#windows)\n  - [Setup](#setup)\n  - [Setup](#setup-1)"
        )
        before = self.snapshot()
        _, err = self.cli(*self.args, status=1)
        self.assertIn("Setup", err)
        self.assertEqual(self.snapshot(), before)

    def test_failed_or_incomplete_generator_output_is_never_applied(self):
        for result in (
            generated("", 1),
            generated(""),
            generated("- [Windows](#windows)"),
        ):
            with self.subTest(result=result):
                self.run_tool.return_value = result
                before = self.snapshot()
                self.cli(*self.args, status=1)
                self.assertEqual(self.snapshot(), before)

    def test_mismatched_labels_or_hierarchy_never_replace_a_note(self):
        for entries in (
            "- [Changed](#changed)\n  - [Windows](#windows)",
            "- [Installation](#installation)\n- [Windows](#windows)",
        ):
            with self.subTest(entries=entries):
                self.run_tool.return_value = generated(entries)
                before = self.snapshot()
                self.cli(*self.args, status=1)
                self.assertEqual(self.snapshot(), before)

    def test_concurrent_edit_wins_over_the_pending_change(self):
        def edit(*args, **kwargs):
            self.note.write_bytes(b"edited by another writer")
            return self.run_tool.return_value

        self.run_tool.side_effect = edit
        self.cli(*self.args, status=1)
        self.assertEqual(self.note.read_bytes(), b"edited by another writer")
        self.assertEqual(set(self.root.iterdir()), {self.note})

    def test_late_permission_failure_cleans_up_temporary_file(self):
        before = self.snapshot()
        with patch.object(
            os, "replace", side_effect=PermissionError("locked")
        ) as replace:
            self.cli(*self.args, status=1)
            replace.assert_called_once()
        self.assertEqual(self.snapshot(), before)

    def test_elevated_changes_require_uppercase_y_from_a_terminal(self):
        self.elevated.return_value = True
        before = self.snapshot()
        for interactive, answer in ((False, "Y"), (True, "y"), (True, "N"), (True, "")):
            with self.subTest(interactive=interactive, answer=answer):
                with patch.object(sys, "stdin", io.StringIO(answer + "\n")) as stream:
                    with patch.object(stream, "isatty", return_value=interactive):
                        self.cli(*self.args, status=1)
                self.assertEqual(self.snapshot(), before)
        with patch.object(sys, "stdin", io.StringIO("Y\n")) as stream:
            self.cli("--dry-run", *self.args)
            self.assertEqual(stream.tell(), 0)
            with patch.object(stream, "isatty", return_value=True):
                _, err = self.cli(*self.args)
        self.assertTrue(err.strip())
        self.assertIn(LINKS, self.note.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
