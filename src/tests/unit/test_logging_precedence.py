"""LR-33: the layers that reach canopy's logging decide each setting in LR-31's order, in the source tree and the built wheel.

PR 3.1 of juniper-ml's logging plan (``notes/JUNIPER_2026-12-26_JUNIPER-ECOSYSTEM_LOGGING-IMPLEMENTATION-PLAN.md``).
``logger.logger.CascorLogger`` resolves its settings through juniper-logging. Seven of LR-31's eight layers have a
route to the level:

- object: ``CascorLogger(name, level=...)`` and the ``level`` property;
- class: ``CascorLogger.set_level``;
- application environment: ``JUNIPER_CANOPY_LOG_LEVEL``;
- project environment: ``JUNIPER_LOG_LEVEL``;
- application config: the ``logging`` section of the application config, through ``LoggerFactory(config_path=...)``;
- project config: the mapping ``CascorLogger._project_config_settings``;
- project constant: juniper-logging's own default, which ``juniper_logging.configure`` holds as a literal, so the
  child replaces the value it hands its resolver.

Canopy keeps no level constant of its own, so the application-constant layer has no route to the level. It has one to
the file name and the directory, and ``test_the_application_constant_layer_decides_the_file_name`` covers it there.

The cases are ``juniper_logging.testing.precedence_cases`` cut down to those seven layers, plus both orders of the
pair that becomes adjacent once the application constant is gone. Each case sets its layers, emits one INFO record
through a family logger in 12-factor mode, and checks that it reaches stdout exactly when the deciding layer's value
is INFO.

One child process runs every case, importing ``logger.logger`` afresh for each. By default the child imports this
source tree. With ``JUNIPER_CANOPY_TEST_WHEEL=1`` it imports whatever is installed, and the test requires that to be
site-packages: CI's build job runs this file that way against the wheel it built (LR-73).
"""

from __future__ import annotations

import json
import os
import subprocess  # nosec B404 - runs this interpreter on a fixed script
import sys
import sysconfig
from pathlib import Path

import pytest
from juniper_logging import LAYERS, LEVELS, default_log_dir
from juniper_logging.testing import PrecedenceCase, precedence_cases

pytestmark = pytest.mark.unit

_SRC = Path(__file__).resolve().parents[2]
_WHEEL = os.environ.get("JUNIPER_CANOPY_TEST_WHEEL") == "1"
ROUTED = ("object", "class", "app_env", "project_env", "app_config", "project_config", "project_constant")
NINE = ("TRACE", "VERBOSE", "DEBUG", "INFO", "STATUS", "WARNING", "ERROR", "CRITICAL", "FATAL")


def _cases() -> list[PrecedenceCase]:
    cases = [case for case in precedence_cases() if any(layer in ROUTED for layer in case.settings)]
    listed = {frozenset(layer for layer in case.settings if layer in ROUTED) for case in cases}
    for upper, lower in zip(ROUTED, ROUTED[1:], strict=False):
        if frozenset({upper, lower}) not in listed:
            for winner, loser in (("INFO", "ERROR"), ("ERROR", "INFO")):
                cases.append(PrecedenceCase(f"canopy-{upper}-over-{lower}-{winner}", {upper: winner, lower: loser}, upper, winner))
    return cases


def _deciding_value(case: PrecedenceCase) -> str:
    """The value of the highest layer the case sets among those with a route to canopy's level."""
    return next(case.settings[layer] for layer in LAYERS if layer in ROUTED and layer in case.settings)


CASES = _cases()

# Shared by both children. A log directory under the test's tmp_path is under the system temp directory on a CI
# runner, and juniper-logging refuses a directory there; lift that one refusal, as its own tests do. The interpreter's
# prefix stays refused.
_PRELUDE = r"""
import contextlib, importlib, io, json, logging, os, sys, warnings
from pathlib import Path
import juniper_logging

importlib.import_module("juniper_logging.sinks")._forbidden_roots = lambda: [Path(sys.prefix).resolve()]


def fresh_logger_module():
    for name in [m for m in sys.modules if m == "logger" or m.startswith("logger.") or m == "audit_log"]:
        del sys.modules[name]
    root = logging.getLogger()
    for handler in root.handlers[:]:
        root.removeHandler(handler)
        handler.close()
    return importlib.import_module("logger.logger")


def captured(action):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        action()
    return out.getvalue(), err.getvalue()
"""

_TABLE_CHILD = _PRELUDE + r"""
jl_configure = importlib.import_module("juniper_logging.configure")
real_resolve = jl_configure.resolve
ENV = {"app_env": "JUNIPER_CANOPY_LOG_LEVEL", "project_env": "JUNIPER_LOG_LEVEL"}
config_path = Path(os.environ["LR33_CONFIG"])
results, origin = {}, None
for index, case in enumerate(json.loads(sys.argv[1])):
    settings, after_import = case["settings"], case["after_import"]
    for name in ENV.values():
        os.environ.pop(name, None)
    for layer, name in ENV.items():
        if layer in settings:
            os.environ[name] = settings[layer]
    config_path.write_text(json.dumps({"logging": {"level": settings["app_config"]} if "app_config" in settings else {}}), encoding="utf-8")

    def resolve(param, _settings=settings, **kwargs):
        # A case that sets the project constant replaces it; any other keeps juniper-logging's own, so the root
        # logger still has a level when the case's only layer is the object's.
        if param == "level" and "project_constant" in _settings:
            kwargs["project_constant"] = _settings["project_constant"]
        return real_resolve(param, **kwargs)

    jl_configure.resolve = resolve
    module = fresh_logger_module()
    origin = module.__file__
    cls = module.CascorLogger
    module.LoggerFactory(config_path=str(config_path))
    if "project_config" in settings:
        cls._project_config_settings = {"level": settings["project_config"]}
    if "class" in settings and "class" not in after_import:
        cls.set_level(settings["class"])
    early_object = settings.get("object") if "object" not in after_import else None
    logger = cls(f"lr33_{index}", level=early_object)
    if "class" in settings and "class" in after_import:
        cls.set_level(settings["class"])
    if "object" in settings and "object" in after_import:
        logger.level = settings["object"]
    out, _ = captured(lambda: logger.info("lr33-marker"))
    results[case["id"]] = "lr33-marker" in out
print("RESULT " + json.dumps({"logger": origin, "juniper_logging": juniper_logging.__file__, "results": results}))
"""

_PROBE_CHILD = _PRELUDE + r"""
probe = json.loads(sys.argv[1])
report = {"pid": os.getpid()}

levels, level_given = {}, os.environ.get("JUNIPER_CANOPY_LOG_LEVEL")
for name in probe.get("levels", []):
    os.environ["JUNIPER_CANOPY_LOG_LEVEL"] = name
    module = fresh_logger_module()
    captured(module.CascorLogger.configure)
    levels[name] = logging.getLogger().level
os.environ.pop("JUNIPER_CANOPY_LOG_LEVEL", None)
if level_given is not None:
    os.environ["JUNIPER_CANOPY_LOG_LEVEL"] = level_given
report["levels"] = levels

if probe.get("chdir"):
    os.chdir(probe["chdir"])
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    module = fresh_logger_module()
    cls = module.CascorLogger
    report["logger"] = module.__file__
    report["handlers_after_import"] = len(logging.getLogger().handlers)
    if probe.get("config"):
        module.LoggerFactory(config_path=probe["config"])
    logger = module.get_system_logger()

    def emit():
        for name in probe.get("emit", ["info"]):
            getattr(logger, name)("probe-marker %s first line\nsecond line", name.upper())
        if probe.get("audit"):
            audit_log = importlib.import_module("audit_log")
            audit_log.configure_audit_logger(probe["audit"], 30, True, mode=cls.get_mode(), log_format=cls.get_format())
            audit_log.log_ws_origin_rejected("/ws/control", "10.0.0.9", "https://evil.example")

    report["stdout"], report["stderr"] = captured(emit)
    report["deprecations"] = [str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)]
report.update(level=cls.get_level(), mode=cls.get_mode(), format=cls.get_format(), dir=str(cls.get_dir()), file=cls.get_file(), log_file=str(cls.log_file()) if cls.log_file() else None)
report["sys_prefix"] = str(Path(sys.prefix).resolve())
report["sinks"] = sorted(type(handler).__name__ for handler in logging.getLogger().handlers if getattr(handler, "_juniper_logging_app", None) == "canopy")
for handler in logging.getLogger().handlers + logging.getLogger("canopy.audit").handlers:
    handler.flush()
tree = Path(os.environ["LR33_TREE"])
report["files"] = {str(path.relative_to(tree)): path.read_text(encoding="utf-8") for path in sorted(tree.rglob("*.log")) if path.is_file()}
print("RESULT " + json.dumps(report))
"""


def _child_env(tmp_path: Path, **variables: str) -> dict[str, str]:
    """The child's environment: no logging variable of the parent's, 12-factor mode, and a per-user log root under ``tmp_path``."""
    scrubbed = ("JUNIPER_CANOPY_LOG_", "JUNIPER_LOG_", "CASCOR_LOG_LEVEL", "CANOPY_LOG_FORMAT", "CASCOR_CONSOLE_LOG_LEVEL", "CASCOR_FILE_LOG_LEVEL")
    env = {k: v for k, v in os.environ.items() if not k.startswith(scrubbed) and k != "PYTHONPATH"}
    env.update({"JUNIPER_CANOPY_LOG_MODE": "12factor", "LR33_CONFIG": str(tmp_path / "app_config.json"), "LR33_TREE": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")})
    if sys.platform == "darwin":
        env["HOME"] = str(tmp_path / "home")  # macOS's default directory is under the home directory, not XDG_STATE_HOME
    env.update(variables)
    if not _WHEEL:
        env["PYTHONPATH"] = str(_SRC)
    return env


def _default_dir(tmp_path: Path) -> Path:
    """The directory custom mode writes when none is set, for the environment ``_child_env`` gives the child."""
    return default_log_dir("juniper-canopy", environ=_child_env(tmp_path)).resolve()


def _run_child(script: str, payload: object, tmp_path: Path, **variables: str) -> dict:
    env = _child_env(tmp_path, **variables)
    proc = subprocess.run([sys.executable, "-c", script, json.dumps(payload)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=600, check=False)  # nosec B603 - fixed argv, this interpreter
    assert proc.returncode == 0, proc.stderr[-3000:]
    result = json.loads(next(line for line in proc.stdout.splitlines() if line.startswith("RESULT "))[len("RESULT ") :])
    expected_root = Path(sysconfig.get_paths()["purelib"]).resolve() if _WHEEL else _SRC
    assert Path(result["logger"]).resolve().is_relative_to(expected_root), f"logger.logger imported from {result['logger']}, expected under {expected_root}"
    return result


def _run_cases(tmp_path: Path) -> dict[str, bool]:
    payload = [{"id": case.id, "settings": {layer: value for layer, value in case.settings.items() if layer in ROUTED}, "after_import": sorted(case.after_import)} for case in CASES]
    result = _run_child(_TABLE_CHILD, payload, tmp_path)
    sys.stdout.write(f"imported: {result['logger']} with {result['juniper_logging']}\n")
    return result["results"]


@pytest.fixture(scope="module")
def emitted(tmp_path_factory: pytest.TempPathFactory) -> dict[str, bool]:
    return _run_cases(tmp_path_factory.mktemp("lr33"))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_the_higher_layer_decides(emitted: dict[str, bool], case: PrecedenceCase) -> None:
    assert emitted[case.id] is (_deciding_value(case) == "INFO"), f"{case.id}: {dict(case.settings)}; of the routed layers {ROUTED}, the highest one set should decide"


def test_the_table_sets_each_adjacent_routed_pair_both_ways() -> None:
    for upper, lower in zip(ROUTED, ROUTED[1:], strict=False):
        orders = {(case.settings[upper], case.settings[lower]) for case in CASES if {layer for layer in case.settings if layer in ROUTED} == {upper, lower}}
        assert orders == {("INFO", "ERROR"), ("ERROR", "INFO")}, f"{upper} over {lower}: {orders}"
    assert {layer for case in precedence_cases() for layer in case.settings} == set(LAYERS)
    assert any(case.id == "issue-814" for case in CASES)


def test_the_application_constant_layer_decides_the_file_name(tmp_path: Path) -> None:
    """Canopy's constant names the file ``juniper_canopy.<pid>.log``, over juniper-logging's ``canopy.<pid>.log``; the application config outranks it."""
    default_dir = _default_dir(tmp_path).relative_to(tmp_path.resolve())
    result = _run_child(_PROBE_CHILD, {}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom")
    assert result["file"] == "juniper_canopy.{pid}.log"
    assert f"{default_dir}/juniper_canopy.{result['pid']}.log" in result["files"]

    config = tmp_path / "named.yaml"
    config.write_text('logging:\n  file: "from-config.{pid}.log"\n', encoding="utf-8")
    result = _run_child(_PROBE_CHILD, {"config": str(config)}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom")
    assert result["file"] == "from-config.{pid}.log"
    assert f"{default_dir}/from-config.{result['pid']}.log" in result["files"]


def test_every_table_level_is_accepted_and_emitted_in_both_modes(tmp_path: Path) -> None:
    """LR-10: each table name is accepted as JUNIPER_CANOPY_LOG_LEVEL, and the family emits at each of the nine names in both modes."""
    methods = [name.lower() for name in NINE]
    result = _run_child(_PROBE_CHILD, {"levels": [name.lower() for name in LEVELS], "emit": methods}, tmp_path, JUNIPER_CANOPY_LOG_LEVEL="TRACE")
    assert result["levels"] == {name.lower(): number for name, number in LEVELS.items()}
    for name in NINE:
        assert f"[{name}] probe-marker {name} first line" in result["stdout"]

    result = _run_child(_PROBE_CHILD, {"emit": methods}, tmp_path, JUNIPER_CANOPY_LOG_LEVEL="TRACE", JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(tmp_path / "logs"))
    text = result["files"][f"logs/juniper_canopy.{result['pid']}.log"]
    for name in NINE:
        assert f"[{name}] probe-marker {name} first line" in text


def test_importing_the_logger_installs_no_handler_and_opens_no_file(tmp_path: Path) -> None:
    """No file is opened at import: the module and its three loggers install nothing until the first record."""
    result = _run_child(_PROBE_CHILD, {"emit": []}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(tmp_path / "logs"))
    assert result["handlers_after_import"] == 0
    # The setters and getters set the logging up, and its first record names what was decided (LR-06).
    assert list(result["files"]) == [f"logs/juniper_canopy.{result['pid']}.log"]
    assert "logging: mode=custom format=text level=INFO" in result["files"][f"logs/juniper_canopy.{result['pid']}.log"]


def test_12factor_mode_writes_one_line_per_record_to_stdout_and_no_file(tmp_path: Path) -> None:
    """LR-02: in an unwritable working directory every record is one stdout line, nothing is on stderr, and no file is opened."""
    readonly = tmp_path / "readonly"
    readonly.mkdir()
    readonly.chmod(0o555)
    try:
        result = _run_child(_PROBE_CHILD, {"chdir": str(readonly)}, tmp_path, JUNIPER_CANOPY_LOG_MODE="12factor")
    finally:
        readonly.chmod(0o755)
    lines = [line for line in result["stdout"].splitlines() if "probe-marker" in line]
    assert len(lines) == 1 and "second line" in lines[0], result["stdout"]
    assert "logging: mode=12factor" in result["stdout"]
    assert result["stderr"] == ""
    assert result["files"] == {} and result["log_file"] is None
    assert result["sinks"] == ["StdoutHandler"]


def test_custom_mode_writes_the_process_file_and_the_console(tmp_path: Path) -> None:
    """LR-01, LR-03, LR-44: custom mode, with no code change, writes this process's own file and the console, the same line in both."""
    result = _run_child(_PROBE_CHILD, {}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(tmp_path / "logs"))
    name = f"logs/juniper_canopy.{result['pid']}.log"
    assert list(result["files"]) == [name]
    file_line = next(line for line in result["files"][name].splitlines() if "probe-marker" in line)
    console_line = next(line for line in result["stdout"].splitlines() if "probe-marker" in line)
    assert file_line == console_line
    assert "\033" not in file_line
    # One handler writes the file, and none rotates it.
    assert result["sinks"] == ["BestEffortFileHandler", "StdoutHandler"]


def test_the_default_directory_is_outside_the_interpreter(tmp_path: Path) -> None:
    """LR-40: with no directory set, custom mode writes under the per-user state directory, never inside ``sys.prefix``."""
    result = _run_child(_PROBE_CHILD, {}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom")
    assert result["dir"] == str(_default_dir(tmp_path))
    assert Path(result["dir"]).is_relative_to(tmp_path.resolve())
    assert not Path(result["dir"]).is_relative_to(result["sys_prefix"])
    assert Path(result["log_file"]).parent == Path(result["dir"])


def test_a_directory_that_cannot_be_written_never_raises(tmp_path: Path) -> None:
    """LR-42: the record reaches the console, stderr says so once, and the caller continues."""
    blocked = tmp_path / "blocked"
    blocked.write_text("a file where the log directory should be", encoding="utf-8")
    result = _run_child(_PROBE_CHILD, {"emit": ["info", "warning"]}, tmp_path, JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(blocked))
    assert result["stderr"].count("juniper-logging: cannot write") == 1
    assert "probe-marker INFO first line" in result["stdout"] and "probe-marker WARNING first line" in result["stdout"]
    assert blocked.read_text(encoding="utf-8") == "a file where the log directory should be"


def test_json_format_is_a_setting_apart_from_the_mode(tmp_path: Path) -> None:
    """LR-51: ``format=json`` in either mode writes juniper-observability's keys, with the service and the call site."""
    result = _run_child(_PROBE_CHILD, {}, tmp_path, JUNIPER_CANOPY_LOG_FORMAT="json")
    record = next(json.loads(line) for line in result["stdout"].splitlines() if "probe-marker" in line)
    assert (record["service"], record["level"], record["logger"]) == ("juniper-canopy", "INFO", "system")
    assert "request_id" in record and record["function"] == "emit"

    result = _run_child(_PROBE_CHILD, {}, tmp_path, JUNIPER_CANOPY_LOG_FORMAT="json", JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(tmp_path / "logs"))
    lines = result["files"][f"logs/juniper_canopy.{result['pid']}.log"].splitlines()
    assert [json.loads(line)["service"] for line in lines] == ["juniper-canopy"] * len(lines)
    assert (result["mode"], result["format"]) == ("custom", "json")


def test_the_legacy_names_are_read_with_a_deprecation_warning(tmp_path: Path) -> None:
    """LR-34: CASCOR_LOG_LEVEL and CANOPY_LOG_FORMAT still apply, each with a DeprecationWarning; the canonical name outranks them."""
    result = _run_child(_PROBE_CHILD, {}, tmp_path, CASCOR_LOG_LEVEL="ERROR", CANOPY_LOG_FORMAT="json")
    assert (result["level"], result["format"]) == ("ERROR", "json")
    assert any("CASCOR_LOG_LEVEL" in message for message in result["deprecations"])
    assert any("CANOPY_LOG_FORMAT" in message for message in result["deprecations"])

    result = _run_child(_PROBE_CHILD, {}, tmp_path, CASCOR_LOG_LEVEL="ERROR", JUNIPER_CANOPY_LOG_LEVEL="DEBUG")
    assert result["level"] == "DEBUG"
    assert not any("CASCOR_LOG_LEVEL" in message for message in result["deprecations"])

    # The two per-handler variables are gone: a sink has no level of its own.
    result = _run_child(_PROBE_CHILD, {}, tmp_path, CASCOR_CONSOLE_LOG_LEVEL="ERROR", CASCOR_FILE_LOG_LEVEL="ERROR")
    assert result["level"] == "INFO" and "probe-marker" in result["stdout"]


def test_an_audit_event_reaches_its_channel_at_a_warning_application_level(tmp_path: Path) -> None:
    """LR-90: with the application at WARNING, a ``log_ws_*`` event is written: marked on stdout in 12-factor mode, in its own file in custom mode."""
    result = _run_child(_PROBE_CHILD, {"audit": str(tmp_path / "audit" / "audit.log")}, tmp_path, JUNIPER_CANOPY_LOG_LEVEL="WARNING")
    assert "probe-marker" not in result["stdout"], "the INFO application record is filtered"
    lines = [line for line in result["stdout"].splitlines() if "ws_origin_rejected" in line]
    assert len(lines) == 1 and lines[0].startswith("[audit] [")
    assert json.loads(lines[0][lines[0].index("{") :])["origin"] == "https://evil.example"
    assert result["files"] == {}

    result = _run_child(_PROBE_CHILD, {"audit": str(tmp_path / "audit" / "audit.log")}, tmp_path, JUNIPER_CANOPY_LOG_LEVEL="WARNING", JUNIPER_CANOPY_LOG_MODE="custom", JUNIPER_CANOPY_LOG_DIR=str(tmp_path / "logs"))
    event = json.loads(result["files"]["audit/audit.log"])
    assert (event["event"], event["endpoint"], event["origin"]) == ("ws_origin_rejected", "/ws/control", "https://evil.example")
    assert "ws_origin_rejected" not in result["files"][f"logs/juniper_canopy.{result['pid']}.log"]
    assert "ws_origin_rejected" not in result["stdout"]


if __name__ == "__main__":
    # CI's build job runs this file as a script against the wheel it built, with JUNIPER_CANOPY_TEST_WHEEL=1.
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        results = _run_cases(Path(tmp))
        test_the_default_directory_is_outside_the_interpreter(Path(tmp))
    test_the_table_sets_each_adjacent_routed_pair_both_ways()
    failures = [case.id for case in CASES if results[case.id] is not (_deciding_value(case) == "INFO")]
    if failures:
        raise SystemExit(f"FAIL: {failures}")
    sys.stdout.write(f"PASS {len(CASES)} precedence cases\n")
