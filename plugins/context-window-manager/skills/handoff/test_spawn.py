import base64
import importlib.util
import json
import pathlib
import shlex
import sys
from datetime import datetime

import context_schema
import pytest
import retention

# Load spawn.py by explicit path: the conftest keeps this skill dir off
# sys.path so the two skills' validator.py files never collide.
_SPAWN_PATH = pathlib.Path(__file__).parent / "spawn.py"
_spec = importlib.util.spec_from_file_location("handoff_spawn", _SPAWN_PATH)
spawn = importlib.util.module_from_spec(_spec)
sys.modules["handoff_spawn"] = spawn  # dataclasses resolve their module by name
_spec.loader.exec_module(spawn)

STAGES = [
    spawn.Stage("A-plan", "blue"),
    spawn.Stage("B-implement", "yellow"),
    spawn.Stage("C-review", "green"),
]


def test_stage_advance_swaps_suffix_and_takes_stage_color():
    assert spawn.next_target("task42-A-plan", STAGES, None, "#283593") == spawn.Target(
        "task42-B-implement", "yellow", "yellow"
    )


def test_last_stage_needs_choice_with_all_stages():
    assert spawn.next_target("task42-C-review", STAGES, None, None) == (
        spawn.NeedsChoice(STAGES)
    )


def test_stage_miss_needs_choice():
    assert spawn.next_target("Group 5", STAGES, None, None) == spawn.NeedsChoice(STAGES)


def test_pick_on_miss_appends_stage_suffix():
    assert spawn.next_target("Group 5", STAGES, "B-implement", None) == spawn.Target(
        "Group 5-B-implement", "yellow", "yellow"
    )


def test_pick_on_last_stage_swaps_suffix():
    assert spawn.next_target("task42-C-review", STAGES, "A-plan", None) == (
        spawn.Target("task42-A-plan", "blue", "blue")
    )


def test_no_stages_appends_2_and_inherits_sidebar_color():
    assert spawn.next_target("task42-A-plan", None, None, "#283593") == (
        spawn.Target("task42-A-plan-2", "#283593", None)
    )


def test_no_stages_increments_trailing_number():
    assert spawn.next_target("x-2", None, None, None) == spawn.Target("x-3", None, None)


STAGES_TOML = """
[[spawn.stages]]
suffix = "A-plan"
color = "blue"
[[spawn.stages]]
suffix = "B-implement"
color = "yellow"
[[spawn.stages]]
suffix = "C-review"
color = "green"
"""


def test_load_stages_absent_file_is_none(tmp_path):
    assert spawn.load_stages(tmp_path / "config.toml") is None


def test_load_stages_reads_stages_in_order(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(STAGES_TOML)
    assert spawn.load_stages(cfg) == STAGES


def test_load_stages_invalid_toml_names_path(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("[[spawn.stages]\nsuffix = ")
    with pytest.raises(spawn.SpawnConfigError, match=str(cfg)):
        spawn.load_stages(cfg)


def test_load_stages_stage_without_suffix_names_path(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[[spawn.stages]]\ncolor = "blue"\n')
    with pytest.raises(spawn.SpawnConfigError, match=str(cfg)):
        spawn.load_stages(cfg)


def test_config_survives_retention_prune(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(STAGES_TOML)
    stale = tmp_path / "repo-deadbeef" / "CONTEXT-2026-07-01-00-00-00-aaaaaa.md"
    stale.parent.mkdir()
    stale.write_text("x")
    retention.prune(tmp_path, now=datetime(2026, 11, 11), days=1)  # noqa: DTZ001 - naive local clock under test
    assert not stale.exists()
    assert cfg.read_text() == STAGES_TOML


def test_load_stages_without_spawn_table_is_none(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('other = "x"\n')
    assert spawn.load_stages(cfg) is None


def test_load_stages_non_table_spawn_names_path(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("spawn = 1\n")
    with pytest.raises(spawn.SpawnConfigError, match=str(cfg)):
        spawn.load_stages(cfg)


def _b64(argv):
    return base64.b64encode("\0".join(argv).encode()).decode()


CALLER_ARGV = [
    "/opt/homebrew/bin/claude",
    "--model",
    "claude-opus-5-5[1m]",
    "--effort",
    "high",
    "/rename task42-A-plan",
]


def test_build_launch_keeps_model_and_effort():
    assert spawn.build_launch(_b64(CALLER_ARGV), "task42-B-implement") == (
        "/opt/homebrew/bin/claude --model 'claude-opus-5-5[1m]' --effort high "
        "'/rename task42-B-implement'"
    )


def test_build_launch_drops_other_caller_flags():
    argv = ["claude", "--resume", "abc", "--model", "m", "--verbose"]
    assert spawn.build_launch(_b64(argv), "n") == "claude --model m '/rename n'"


def test_build_launch_quotes_hostile_name():
    name = "it's $HOME now"
    launch = spawn.build_launch(_b64(CALLER_ARGV), name)
    assert shlex.split(launch)[-1] == f"/rename {name}"


def test_build_launch_falls_back_without_argv():
    assert spawn.build_launch(None, "n") == "claude '/rename n'"


def test_build_launch_falls_back_on_bad_base64():
    assert spawn.build_launch("!!not base64!!", "n") == "claude '/rename n'"


def test_build_launch_falls_back_on_non_claude_executable():
    assert spawn.build_launch(_b64(["codex", "--model", "x"]), "n") == (
        "claude '/rename n'"
    )


# Trimmed from real `cmux workspace list --json` / `workspace-group list --json`.
WORKSPACES = {
    "window_ref": "window:1",
    "workspaces": [
        {
            "id": "741DF5C3-496E-4847-99EF-F849CDCCB0EA",
            "ref": "workspace:1000130000",
            "title": "Group 5",
            "custom_color": None,
            "current_directory": "/home/u/aoc",
        },
        {
            "id": "513AD23D-2E08-4649-8E4C-41905E219D52",
            "ref": "workspace:1000130213",
            "title": "task42-A-plan",
            "custom_color": "#283593",
            "current_directory": "/home/u/sct",
            "pinned": False,
        },
    ],
}
GROUPS = {
    "window_ref": "window:1",
    "groups": [
        {
            "ref": "workspace_group:1000130000",
            "name": "ADHOC",
            "member_workspace_refs": ["workspace:1000130000"],
        },
        {
            "ref": "workspace_group:1000130051",
            "name": "task42",
            "member_workspace_refs": ["workspace:1000130214", "workspace:1000130213"],
        },
    ],
}


def test_find_caller_matches_id():
    assert spawn.find_caller(WORKSPACES, "513AD23D-2E08-4649-8E4C-41905E219D52") == {
        "ref": "workspace:1000130213",
        "title": "task42-A-plan",
        "custom_color": "#283593",
        "current_directory": "/home/u/sct",
    }


def test_find_caller_unknown_id_is_none():
    assert spawn.find_caller(WORKSPACES, "nope") is None


def test_find_group_holds_ref():
    assert spawn.find_group(GROUPS, "workspace:1000130213")["name"] == "task42"


def test_find_group_ungrouped_is_none():
    assert spawn.find_group(GROUPS, "workspace:42") is None


def test_load_stages_reads_optional_sidebar(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(
        '[[spawn.stages]]\nsuffix = "B"\ncolor = "yellow"\nsidebar = "#7D6608"\n'
    )
    assert spawn.load_stages(cfg) == [spawn.Stage("B", "yellow", "#7D6608")]


def test_load_stages_non_string_sidebar_names_path(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[[spawn.stages]]\nsuffix = "B"\nsidebar = 7\n')
    with pytest.raises(spawn.SpawnConfigError, match=str(cfg)):
        spawn.load_stages(cfg)


def test_stage_sidebar_overrides_color_for_cmux_only():
    stages = [
        spawn.Stage("A-plan", "blue"),
        spawn.Stage("B-implement", "yellow", "#7D6608"),
    ]
    assert spawn.next_target("t-A-plan", stages, None, None) == spawn.Target(
        "t-B-implement", "#7D6608", "yellow"
    )


def _main(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["spawn.py", "--resume-command", "RESUME"])
    spawn.main()
    return json.loads(capsys.readouterr().out)


def test_main_turns_an_exception_before_create_into_skipped_json(monkeypatch, capsys):
    def boom(*_args):
        raise RuntimeError("boom")

    monkeypatch.setattr(spawn, "run", boom)
    out = _main(monkeypatch, capsys)
    assert (out["status"], out["ref"]) == ("skipped", None)
    assert out["reason"] == "unexpected RuntimeError: boom"


def test_main_keeps_the_created_ref_when_an_exception_follows(monkeypatch, capsys):
    def boom(_resume, _stage, _timeout, result):
        result["status"], result["ref"] = "spawned", "workspace:9"
        raise RuntimeError("boom")

    monkeypatch.setattr(spawn, "run", boom)
    out = _main(monkeypatch, capsys)
    assert (out["status"], out["ref"], out["reason"]) == (
        "spawned",
        "workspace:9",
        None,
    )
    assert out["notices"] == [
        "unexpected RuntimeError: boom; paste this in the new session by hand: RESUME"
    ]


@pytest.fixture
def no_tomllib(monkeypatch, tmp_path):
    """spawn.py loaded fresh with `import tomllib` failing, as on Python < 3.11,
    and set up to run inside a fake cmux session with SAVE_ROOT at tmp_path."""
    monkeypatch.setitem(sys.modules, "tomllib", None)
    spec = importlib.util.spec_from_file_location("handoff_spawn_no_toml", _SPAWN_PATH)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "handoff_spawn_no_toml", mod)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys, "path", [*sys.path])  # run() prepends the lib dir
    monkeypatch.setattr(context_schema, "SAVE_ROOT", tmp_path)
    monkeypatch.delenv("SCT_CWM_SPAWN", raising=False)
    monkeypatch.setenv("CMUX_WORKSPACE_ID", "ws")
    monkeypatch.setattr(mod.shutil, "which", lambda _name: "/fake/cmux")
    return mod


def test_without_tomllib_absent_config_keeps_default_naming(no_tomllib, monkeypatch):
    calls = []

    def fake_json(*args):
        calls.append(args)
        if args[:2] == ("workspace", "list"):
            caller = {"id": "ws", "ref": "workspace:5", "title": "t-A-plan"}
            return {"workspaces": [caller]}
        if args[:2] == ("workspace-group", "list"):
            return {"groups": []}
        return None

    monkeypatch.setattr(no_tomllib, "_cmux_json", fake_json)
    assert no_tomllib.tomllib is None
    result = no_tomllib.run("RESUME", None, 1, no_tomllib.new_result())
    assert result["name"] == "t-A-plan-2"
    assert calls[-1][:2] == ("workspace", "create")


def test_without_tomllib_present_config_skips_naming_path(no_tomllib, tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text(STAGES_TOML)
    result = no_tomllib.run("RESUME", None, 1, no_tomllib.new_result())
    assert result["status"] == "skipped"
    assert result["reason"] == (
        f"bad spawn config: {cfg}: reading it needs Python 3.11+ (tomllib)"
    )


FIXTURES = pathlib.Path(__file__).parent / "fixtures"
# The lines typed into the fixture screens (real cmux read-screen captures).
RESUME_LINE = (
    "/context-window-manager:resume --context-file /Users/dev/.config/sct/"
    "context-window-manager/feat-task42-handoff-spawn-verify-the-resume-line-"
    "submitted-and-retry-enter-adace05d/CONTEXT-2026-12-10-15-49-49-a039b6.md"
    " and continue"
)
PLAIN_LINE = (
    "Reply with only the word ok and nothing else. This sentence pads the prompt "
    "for the task42 reproduction so it wraps across rows in a narrow pane"
)


def _screen(name):
    return (FIXTURES / name).read_text()


def test_prompt_state_wrapped_line_in_the_box_is_held():
    assert spawn._prompt_state(_screen("screen-unsubmitted.txt"), RESUME_LINE) == "held"


def test_prompt_state_ignores_the_scrollback_echo():
    screen = _screen("screen-submitted.txt")
    assert "❯ Reply with only the word ok" in screen  # echoed above the box
    assert spawn._prompt_state(screen, PLAIN_LINE) == "clear"


def test_prompt_state_empty_box_is_clear():
    assert spawn._prompt_state(_screen("screen-empty.txt"), RESUME_LINE) == "clear"


def test_prompt_state_pasted_placeholder_counts_as_held():
    assert spawn._prompt_state(_screen("screen-pasted.txt"), RESUME_LINE) == "held"


@pytest.mark.parametrize("screen", ["", "no input box here\n❯ \n"])
def test_prompt_state_unrecognized_screen_is_unknown(screen):
    assert spawn._prompt_state(screen, RESUME_LINE) == "unknown"


DIALOG = "───\n  Allow this tool call?\n  1. Yes\n  2. No\n───\n"


def test_prompt_state_real_permission_dialog_is_unknown():
    # A real capture: the dialog replaces the input box, leaving one rule row
    # and no stale box above it, so the screen cannot confirm a submit.
    screen = _screen("screen-dialog.txt")
    assert "Do you want to proceed?" in screen
    assert spawn._prompt_state(screen, "Create an empty file") == "unknown"


def test_prompt_state_rules_without_a_prompt_marker_is_unknown():
    assert spawn._prompt_state(DIALOG, RESUME_LINE) == "unknown"


def test_prompt_state_prefix_wrapped_mid_word_across_box_rows_is_held():
    rows = _screen("screen-empty.txt").splitlines()
    i = rows.index("❯")
    rows[i : i + 1] = [
        "❯ /context-window-man",
        "  ager:resume --context-file /Users/dev/x",
    ]
    assert all("/context-window-manager:resume" not in r for r in rows)
    assert spawn._prompt_state("\n".join(rows), RESUME_LINE) == "held"


def _record_cmux(monkeypatch, results):
    """Replace _cmux with a recorder; `results` maps the subcommand to its return.

    A list under "read-screen" is served one screen per read, the last repeating.
    `time.sleep` is replaced by a recorder too; its calls go in `calls.sleeps`.
    """
    calls = _Calls()
    screens = results.get("read-screen")

    def fake(*args):
        calls.append(args)
        calls.events.append(args[0])
        if args[0] == "read-screen" and isinstance(screens, list):
            return screens.pop(0) if len(screens) > 1 else screens[0]
        return results.get(args[0], "")

    monkeypatch.setattr(spawn, "_cmux", fake)
    monkeypatch.setattr(spawn.time, "sleep", calls.sleep)
    return calls


class _Calls(list):
    def __init__(self):
        super().__init__()
        self.sleeps = []
        self.events = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.events.append("sleep")


HELD = _screen("screen-unsubmitted.txt")
CLEAR = _screen("screen-empty.txt")


def test_send_submitted_on_first_enter(monkeypatch):
    calls = _record_cmux(monkeypatch, {"read-screen": [CLEAR]})
    assert spawn._send("workspace:9", RESUME_LINE) == "submitted"
    assert calls == [
        ("send", "--workspace", "workspace:9", RESUME_LINE),
        ("send-key", "--workspace", "workspace:9", "Enter"),
        ("read-screen", "--workspace", "workspace:9"),
    ]
    assert calls.sleeps == [spawn.SUBMIT_DELAY]


def test_send_submitted_on_third_enter(monkeypatch):
    calls = _record_cmux(monkeypatch, {"read-screen": [HELD, HELD, CLEAR]})
    assert spawn._send("workspace:9", RESUME_LINE) == "submitted"
    assert [c[0] for c in calls].count("send-key") == 3
    # The delay comes between each Enter and the screen read that checks it.
    assert calls.events == ["send"] + ["send-key", "sleep", "read-screen"] * 3
    assert calls.sleeps == [spawn.SUBMIT_DELAY] * 3


def test_send_never_submitted_stops_at_the_budget(monkeypatch):
    calls = _record_cmux(monkeypatch, {"read-screen": [HELD]})
    assert spawn._send("workspace:9", RESUME_LINE) == "unsubmitted"
    assert [c[0] for c in calls].count("send-key") == spawn.SUBMIT_ATTEMPTS
    assert spawn._last_failure["detail"] == (
        f"line still in the prompt after {spawn.SUBMIT_ATTEMPTS} Enter attempts"
    )


def test_send_unreadable_screen_stops_unconfirmed_without_retry(monkeypatch):
    calls = _record_cmux(monkeypatch, {"read-screen": None})
    assert spawn._send("workspace:9", RESUME_LINE) == "unconfirmed"
    assert [c[0] for c in calls].count("send-key") == 1
    assert spawn._last_failure["detail"].startswith("submit not confirmed")


def test_send_unrecognized_screen_stops_unconfirmed_without_retry(monkeypatch):
    calls = _record_cmux(monkeypatch, {"read-screen": [DIALOG]})
    assert spawn._send("workspace:9", RESUME_LINE) == "unconfirmed"
    assert [c[0] for c in calls].count("send-key") == 1
    assert spawn._last_failure["detail"] == (
        "submit not confirmed: no recognizable prompt box on screen"
    )


def test_send_failure_skips_enter(monkeypatch):
    calls = _record_cmux(monkeypatch, {"send": None})
    assert spawn._send("workspace:9", "LINE") == "failed"
    assert calls == [("send", "--workspace", "workspace:9", "LINE")]


def test_send_enter_failure_is_not_retried(monkeypatch):
    calls = _record_cmux(monkeypatch, {"send-key": None})
    assert spawn._send("workspace:9", "LINE") == "failed"
    assert [c[0] for c in calls] == ["send", "send-key"]
