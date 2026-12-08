"""The resume recipe's Bash blocks must pass the cobtask-workflow wave guard.

The guard's backstop refuses any Bash call that holds a brace and names
`.config/sct`. Every resume binds a handoff path under
`~/.config/sct/context-window-manager/`, so a `${...}` expansion in a recipe
block gets the whole resume refused.

The brace check reads the whole Steps 0 to 3 region instead of parsing
Markdown: any brace there fails, in a block or in prose. A new block cannot
slip past it, however it is fenced or nested.
"""

import importlib
import re
import sys
import uuid
from pathlib import Path

import pytest

SKILL_PATH = Path(__file__).with_name("SKILL.md")
PLUGIN_ROOT = Path(__file__).resolve().parents[2]
# The loader replaces this with a literal path before the agent sees the skill.
PLUGIN_ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}"
BINDING = (
    'explicit_context_file="$HOME/.config/sct/context-window-manager/'
    'repo-slug/CONTEXT-2026-12-01-00-00-00.md and continue"\n'
)
# The Step 1 picker block names its candidate with a placeholder the agent
# fills in before running it.
PICKER_PLACEHOLDER = '"<name>"'
PICKER_NAME = '"CONTEXT-2026-12-01-00-00-00.md"'
# Shell fences: backtick or tilde runs of 3 or more, any indent, and a bash,
# sh, shell or zsh info string.
_FENCE_INFO = r" *(?:bash|sh|shell|zsh)\b[^\n]*"
_SHELL_FENCE_OPEN = re.compile(
    r"^ *(?:`{3,}|~{3,})" + _FENCE_INFO + r"$", re.MULTILINE | re.IGNORECASE
)
_SHELL_BLOCK = re.compile(
    r"^( *)(`{3,}|~{3,})" + _FENCE_INFO + r"\n(.*?)\n\1\2[ \t]*$",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)


def _recipe_region() -> str:
    text = SKILL_PATH.read_text()
    region = text[
        text.index("### Step 0:") : text.index("### Step 4: Confirm Direction")
    ]
    return region.replace(PLUGIN_ROOT_VAR, str(PLUGIN_ROOT))


def _unexpected_brace_lines(region: str) -> list[str]:
    return [line for line in region.splitlines() if re.search(r"[{}]", line)]


def test_resume_recipe_region_has_no_brace():
    offenders = _unexpected_brace_lines(_recipe_region())
    assert offenders == [], f"brace in Steps 0 to 3: {offenders}"


def test_brace_check_catches_a_brace_however_it_is_fenced():
    region = "\n".join(  # noqa: FLY002 - one list item per fixture line
        [
            "### Step 1: one",
            "<!-- an aside",
            "```text",
            "-->",
            "- - - inner",
            "      ~~~~sh",
            '      echo "${HOME}"',
            "      ~~~~",
            "Prose with `{name}` is flagged too.",
        ]
    )
    assert _unexpected_brace_lines(region) == [
        '      echo "${HOME}"',
        "Prose with `{name}` is flagged too.",
    ]


def _shell_blocks(region: str) -> list[str]:
    bodies = [body for _, _, body in _SHELL_BLOCK.findall(region)]
    # Every shell fence opener must yield a block, so none skips the guard.
    assert len(bodies) == len(_SHELL_FENCE_OPEN.findall(region)), (
        "unmatched shell fence"
    )
    return bodies


def _recipe_blocks() -> list[str]:
    blocks = [
        BINDING + body.replace(PICKER_PLACEHOLDER, PICKER_NAME)
        for body in _shell_blocks(_recipe_region())
    ]
    assert blocks, "no shell blocks found in Steps 0 to 3"
    return blocks


def test_shell_block_extraction_covers_alternate_fences():
    region = "\n".join(  # noqa: FLY002 - one list item per fixture line
        [
            "~~~bash",
            "echo tilde",
            "~~~",
            "  ```zsh",
            "  echo zsh",
            "  ```",
            "````shell",
            "echo long",
            "````",
        ]
    )
    assert _shell_blocks(region) == ["echo tilde", "  echo zsh", "echo long"]


def test_shell_block_extraction_fails_on_an_unclosed_fence():
    region = "\n".join(  # noqa: FLY002 - one list item per fixture line
        ["```bash", "echo one", "```", "~~~sh", "echo two"]
    )
    with pytest.raises(AssertionError, match="unmatched shell fence"):
        _shell_blocks(region)


def test_extraction_covers_the_picker_block():
    assert any(PICKER_NAME in block for block in _recipe_blocks())


def _version_key(src: Path) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in src.parent.name.split("."))
    except ValueError:
        return (-1,)


def _forget_package(package: str) -> None:
    stale = [m for m in sys.modules if m == package or m.startswith(package + ".")]
    for mod in stale:
        del sys.modules[mod]
    importlib.invalidate_caches()


def _import_wave_guard(home=None, package="cobtask_workflow"):
    """Import wave_guard from the environment, else the newest cached copy that imports."""
    name = f"{package}.wave_guard"
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001 - fall back to the plugin cache on any import failure
        _forget_package(package)
    root = Path.home() if home is None else home
    srcs = sorted(
        root.glob(".claude/plugins/cache/*/cobtask-workflow/*/src"),
        key=_version_key,
        reverse=True,
    )
    for src in srcs:
        sys.path.insert(0, str(src))
        try:
            return importlib.import_module(name)
        except Exception:  # noqa: BLE001 - a broken cached copy may raise anything
            _forget_package(package)
        finally:
            sys.path.remove(str(src))
    return None


def _fake_package() -> str:
    # A unique name the environment cannot import, so the cache path runs.
    return "cwm_fake_guard_" + uuid.uuid4().hex


def _write_cached_guard(home: Path, version: str, package: str, body: str) -> None:
    pkg = (
        home
        / ".claude"
        / "plugins"
        / "cache"
        / "mkt"
        / "cobtask-workflow"
        / version
        / "src"
        / package
    )
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "wave_guard.py").write_text(body)


def test_import_falls_back_to_cache_when_environment_import_fails(tmp_path):
    package = _fake_package()
    _write_cached_guard(tmp_path, "0.9.0", package, 'ORIGIN = "0.9.0"\n')
    try:
        guard = _import_wave_guard(home=tmp_path, package=package)
        assert guard is not None
        assert guard.ORIGIN == "0.9.0"
        assert not any(str(tmp_path) in p for p in sys.path)
    finally:
        _forget_package(package)


def test_import_skips_broken_newer_cache_for_older_copy(tmp_path):
    package = _fake_package()
    _write_cached_guard(tmp_path, "0.10.0", package, 'raise RuntimeError("broken")\n')
    _write_cached_guard(tmp_path, "0.9.0", package, 'ORIGIN = "0.9.0"\n')
    _write_cached_guard(tmp_path, "0.2.0", package, 'ORIGIN = "0.2.0"\n')
    try:
        guard = _import_wave_guard(home=tmp_path, package=package)
        assert guard is not None
        assert guard.ORIGIN == "0.9.0"
        assert not any(str(tmp_path) in p for p in sys.path)
    finally:
        _forget_package(package)


def test_import_returns_none_when_no_cached_copy_imports(tmp_path):
    package = _fake_package()
    _write_cached_guard(tmp_path, "0.10.0", package, 'raise RuntimeError("broken")\n')
    try:
        assert _import_wave_guard(home=tmp_path, package=package) is None
        assert package not in sys.modules
        assert not any(str(tmp_path) in p for p in sys.path)
    finally:
        _forget_package(package)


def test_resume_recipe_blocks_pass_wave_guard(tmp_path):
    wave_guard = _import_wave_guard()
    if wave_guard is None:
        pytest.skip("cobtask_workflow.wave_guard is not importable")
    for cmd in _recipe_blocks():
        assert wave_guard._bash_reason(cmd, str(tmp_path)) is None, cmd
