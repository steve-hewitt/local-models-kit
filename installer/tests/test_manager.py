"""Behavior tests for the Local Models Kit manager, against a fake Windows
machine (fake_platform.py). Run from anywhere:

    python3 -m unittest discover -s installer/tests

Every test uses a fresh temp machine. The required coverage from the
installer build plan: install makes doctor healthy; a second install
is all SKIP and rewrites nothing; an injected mid-install failure
resumes from state; doctor catches a tampered config and repair
fixes it; the .wslconfig merge preserves user lines with exactly one
managed block after two installs; config substitution at 131072 and
at 262144 with Qwen held at 131072; install merges providers without
taking over a user model; uninstall removes only the kit provider
blocks and keeps models by default; uninstall on a never-installed
root is a safe no-op.
"""

import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "manager"))

import local_models_kit_manager as mgr  # noqa: E402
from fake_platform import FakePlatform  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
DISTRO = "Ubuntu"


class ManagerCase(unittest.TestCase):
    def setUp(self):
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        for key in ("LOCAL_MODELS_KIT_FAIL_STEP", "WITH_FLINT", "WITH_QWEN",
                    "WITH_QWEN4", "WITH_GLIMMER", "WITH_SPARK",
                    "NUM_CTX", "WITH_COMFYUI", "LOCAL_MODELS_KIT_ROOT",
                    "LOCAL_MODELS_KIT_SOURCE_ROOT"):
            os.environ.pop(key, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.platform = FakePlatform(self.base)
        self.root = self.base / "LocalModelsKit"
        self.lines = []
        self.mgr = mgr.Manager(self.root, self.platform, out=self.lines.append)
        # A bare install is the full stack now, ComfyUI included,
        # so shrink the pinned ComfyUI sizes exactly as
        # test_comfyui's ComfyCase does (same reasoning: the
        # assertions stay self-consistent, and no test truncates
        # 21 GB of sparse files). The real pins are asserted as a
        # manifest in test_comfyui's TestComfyManifestPins.
        self._real_models = mgr.COMFY_MODELS
        self._real_archive_size = mgr.COMFY_ARCHIVE_SIZE
        self._real_models_bytes = mgr.COMFY_MODELS_BYTES
        mgr.COMFY_MODELS = {
            fn: (sub, 100_000 + 1_000 * i, sha, url)
            for i, (fn, (sub, _size, sha, url))
            in enumerate(self._real_models.items())}
        mgr.COMFY_ARCHIVE_SIZE = 2_048
        mgr.COMFY_MODELS_BYTES = sum(v[1] for v in mgr.COMFY_MODELS.values())

    def tearDown(self):
        mgr.COMFY_MODELS = self._real_models
        mgr.COMFY_ARCHIVE_SIZE = self._real_archive_size
        mgr.COMFY_MODELS_BYTES = self._real_models_bytes
        self._env.stop()
        self.tmp.cleanup()

    # ----- helpers -----

    def new_manager(self):
        self.lines = []
        self.mgr = mgr.Manager(self.root, self.platform, out=self.lines.append)
        return self.mgr

    def install(self, **kw):
        return self.mgr.verb_install(**kw)

    def config_path(self):
        return f"{self.platform.home_in_wsl}/.config/opencode/opencode.json"

    def installed_config(self):
        data = self.platform.wsl_read_file(DISTRO, self.config_path())
        self.assertIsNotNone(data, "config should be installed")
        return data

    def step_lines(self, verb):
        return [l for l in self.lines if l.startswith(verb + " ")]

    def assert_doctor_healthy(self, manager=None):
        manager = manager or self.mgr
        items = manager.doctor_items()
        fails = [i for i in items if i["status"] == "FAIL"]
        self.assertEqual(fails, [], f"doctor should be healthy: {fails}")
        return items


class TestInstall(ManagerCase):
    def test_install_makes_doctor_healthy(self):
        self.assertEqual(self.install(), 0)
        items = self.assert_doctor_healthy()
        by_name = {i["name"]: i["status"] for i in items}
        for name in ("W1 ollama", "W2 env vars", "W5 variants",
                     "B1 .wslconfig", "L2 opencode", "L3 config",
                     "L4 client smoke"):
            self.assertEqual(by_name[name], "PASS", name)
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertEqual(state["kit_version"], mgr.KIT_VERSION)
        for step_id in mgr.STEP_ORDER:
            self.assertIn(step_id, state["steps"], step_id)
        self.assertEqual(self.platform.pulled,
                         ["flint", "qwen3:30b-a3b"])
        self.assertEqual(self.platform.created,
                         ["flint-opencode", "qwen-opencode"])

    def test_second_install_all_skip_and_rewrites_nothing(self):
        self.assertEqual(self.install(with_qwen=True), 0)
        watched = [self.platform.user_profile_dir() / ".wslconfig"]
        config_real = self.platform._map(DISTRO, self.config_path())
        watched.append(config_real)
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in watched}

        self.new_manager()
        self.assertEqual(self.install(with_qwen=True), 0)
        for step_id in mgr.STEP_ORDER:
            self.assertTrue(
                any(l.startswith(f"SKIP {step_id} ") for l in self.lines),
                f"{step_id} should SKIP on the second run: {self.lines}")
        self.assertEqual(self.step_lines("DONE"), [])
        after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in watched}
        self.assertEqual(before, after,
                         "an idempotent rerun must not rewrite correct files")

    def test_install_resumes_after_injected_failure(self):
        with mock.patch.dict(os.environ, {"LOCAL_MODELS_KIT_FAIL_STEP": "W4"}):
            with self.assertRaises(mgr.StepError):
                self.install()
        state = json.loads((self.root / "state.json").read_bytes())
        for done_step in ("W1", "W2", "W3"):
            self.assertIn(done_step, state["steps"], done_step)
        self.assertNotIn("W4", state["steps"])
        self.assertEqual(self.platform.pulled, [])

        self.new_manager()
        self.assertEqual(self.install(), 0)
        self.assertTrue(any(l.startswith("SKIP W1 ") for l in self.lines))
        self.assertEqual(self.platform.pulled,
                         ["flint", "qwen3:30b-a3b"])
        self.assert_doctor_healthy(self.mgr)

    def test_preflight_reports_blockers_and_changes_nothing(self):
        self.platform.free_bytes = 1_000_000_000  # 1 GB: far too small
        self.assertEqual(self.install(), 1)
        self.assertTrue(any("Disk space" in l for l in self.lines))
        self.assertEqual(self.platform.pulled, [])
        self.assertFalse((self.root / "state.json").exists()
                         and json.loads((self.root / "state.json").read_bytes())
                         .get("steps"),
                         "no step may be recorded when preflight blocks")

    def test_preflight_names_a_missing_distro(self):
        self.assertEqual(self.install(distro="Debian"), 1)
        self.assertTrue(any("WSL distro" in l and "Debian" in l
                            for l in self.lines))

    def test_preflight_budgets_only_models_still_to_pull(self):
        # Flint and Qwen already on disk, Qwen4 the only new pull:
        # the budget is Qwen4 plus spare (47 GB), not all three
        # models plus spare (89 GB).
        self.platform.ollama_installed = True
        self.platform.server_running = True
        self.platform.tags = {"flint:latest": {"num_ctx": None},
                              "qwen3:30b-a3b": {"num_ctx": None}}
        self.platform.free_bytes = 40_000_000_000
        self.assertEqual(self.install(with_qwen4=True), 1)
        self.assertTrue(any("Disk space" in l and "47 GB needed" in l
                            and "qwen4" in l for l in self.lines),
                        self.lines)
        self.assertEqual(self.platform.pulled, [])

        self.platform.free_bytes = 50_000_000_000
        self.new_manager()
        self.assertEqual(self.install(with_qwen4=True), 0)
        self.assertEqual(self.platform.pulled, ["qwen4"])


class TestDoctorRepair(ManagerCase):
    def test_tampered_config_is_detected_and_repaired(self):
        self.assertEqual(self.install(), 0)
        desired = self.installed_config()
        tampered = json.loads(desired)
        tampered["provider"]["ollama"]["models"]["flint-opencode:latest"][
            "limit"]["context"] = 999
        self.platform.wsl_write_file(
            DISTRO, self.config_path(),
            (json.dumps(tampered, indent=2) + "\n").encode())

        items = self.mgr.doctor_items()
        l3 = [i for i in items if i["name"] == "L3 config"]
        self.assertEqual(l3[0]["status"], "FAIL")

        self.new_manager()
        self.assertEqual(self.mgr.verb_repair(), 0)
        self.assertTrue(any(l.startswith("FIX L3 ") for l in self.lines))
        self.assertEqual(self.installed_config(), desired)
        self.assert_doctor_healthy(self.mgr)

    def test_repair_without_install_says_so(self):
        self.assertEqual(self.mgr.verb_repair(), 1)
        self.assertTrue(any("Nothing to repair" in l for l in self.lines))


class TestConfigMerge(ManagerCase):
    """The kit installs providers as options and never takes over the
    user's top-level model unless install --set-default asks it to."""

    USER_CONFIG = {
        "$schema": "https://opencode.ai/config.json",
        "model": "anthropic/claude-sonnet-5",
        "theme": "user-theme",
        "provider": {
            "unrelated": {
                "npm": "@ai-sdk/openai-compatible",
                "options": {"baseURL": "http://localhost:9999/v1"},
                "models": {"keep-me": {"name": "Keep me"}},
            }
        },
        "mcp": {"local": {"type": "local", "command": ["true"]}},
    }

    def write_user_config(self):
        self.platform.wsl_write_file(
            DISTRO, self.config_path(),
            (json.dumps(self.USER_CONFIG, indent=2) + "\n").encode())

    def write_old_kit_config(self):
        old = mgr.render_config(131072, set_default=True)
        self.platform.wsl_write_file(DISTRO, self.config_path(), old)
        self.mgr.resolve_choices(set_default=False)
        self.mgr.save_state()
        state = json.loads((self.root / "state.json").read_bytes())
        state["opencode_config"] = {
            "path": self.config_path(),
            "had_previous": False,
            "installed_sha256": mgr.sha256_bytes(old),
        }
        (self.root / "state.json").write_text(
            json.dumps(state, indent=2) + "\n")

    def test_fresh_install_writes_no_model_field(self):
        self.assertEqual(self.install(), 0)
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        self.assertEqual(set(cfg), {"$schema", "provider"})

    def test_install_preserves_user_model_and_unrelated_entries(self):
        self.write_user_config()
        self.assertEqual(self.install(), 0)
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], self.USER_CONFIG["model"])
        self.assertEqual(cfg["theme"], self.USER_CONFIG["theme"])
        self.assertEqual(cfg["mcp"], self.USER_CONFIG["mcp"])
        self.assertEqual(cfg["provider"]["unrelated"],
                         self.USER_CONFIG["provider"]["unrelated"])
        for key in mgr.KIT_PROVIDER_KEYS:
            self.assertIn(key, cfg["provider"])

    def test_set_default_writes_the_primary_pinned_model(self):
        self.assertEqual(self.install(set_default=True), 0)
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/flint-opencode:latest")
        state = json.loads((self.root / "state.json").read_bytes())
        record = state["opencode_config"]
        self.assertTrue(record["default_set_by_kit"])
        self.assertEqual(record["kit_model"], "ollama/flint-opencode:latest")
        self.assertFalse(record["previous_model_present"])

    def test_set_default_without_flint_writes_qwen(self):
        self.assertEqual(self.install(with_flint=False, set_default=True), 0)
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/qwen-opencode:latest")

    def test_upgrade_removes_a_kit_imposed_old_default(self):
        self.write_old_kit_config()
        self.new_manager()
        self.assertEqual(self.install(), 0)
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        self.assertTrue(any("kit-imposed old default" in line
                            for line in self.lines), self.lines)

    def test_doctor_accepts_user_keys_and_extra_provider_models(self):
        self.assertEqual(self.install(), 0)
        cfg = json.loads(self.installed_config())
        cfg["model"] = "anthropic/claude-sonnet-5"
        cfg["theme"] = "user-theme"
        cfg["mcp"] = {"local": {"type": "local", "command": ["true"]}}
        cfg["provider"]["unrelated"] = {"models": {"keep-me": {}}}
        cfg["provider"]["headroom"]["models"]["gpt-4o"] = {
            "name": "GPT-4o", "limit": {"context": 128000, "output": 16384}}
        cfg["provider"]["headroom"].pop("whitelist", None)
        self.platform.wsl_write_file(
            DISTRO, self.config_path(),
            (json.dumps(cfg, indent=2) + "\n").encode())
        items = self.mgr.doctor_items()
        l3 = [i for i in items if i["name"] == "L3 config"][0]
        self.assertEqual(l3["status"], "PASS", l3)

    def test_doctor_fails_when_a_kit_provider_limit_is_wrong(self):
        self.assertEqual(self.install(), 0)
        cfg = json.loads(self.installed_config())
        cfg["provider"]["ollama"]["models"]["flint-opencode:latest"][
            "limit"]["output"] = 1
        self.platform.wsl_write_file(
            DISTRO, self.config_path(),
            (json.dumps(cfg, indent=2) + "\n").encode())
        items = self.mgr.doctor_items()
        l3 = [i for i in items if i["name"] == "L3 config"][0]
        self.assertEqual(l3["status"], "FAIL", l3)
        self.assertIn("limits differ", l3["detail"])

    def test_uninstall_restores_a_prior_user_default_and_keeps_other_keys(self):
        self.write_user_config()
        self.assertEqual(self.install(set_default=True), 0)
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/flint-opencode:latest")
        self.assertEqual(cfg["provider"]["unrelated"],
                         self.USER_CONFIG["provider"]["unrelated"])
        state = json.loads((self.root / "state.json").read_bytes())
        record = state["opencode_config"]
        self.assertTrue(record["previous_model_present"])
        self.assertEqual(record["previous_model"],
                         self.USER_CONFIG["model"])

        self.assertEqual(self.mgr.verb_uninstall(), 0)
        cfg = json.loads(self.platform.wsl_read_file(
            DISTRO, self.config_path()))
        self.assertEqual(cfg["model"], self.USER_CONFIG["model"])
        self.assertEqual(cfg["theme"], self.USER_CONFIG["theme"])
        self.assertEqual(cfg["mcp"], self.USER_CONFIG["mcp"])
        self.assertEqual(cfg["provider"]["unrelated"],
                         self.USER_CONFIG["provider"]["unrelated"])
        for key in mgr.KIT_PROVIDER_KEYS:
            self.assertNotIn(key, cfg["provider"])

    def test_uninstall_removes_a_kit_set_default_when_none_existed(self):
        self.assertEqual(self.install(set_default=True), 0)
        self.assertEqual(self.mgr.verb_uninstall(), 0)
        self.assertIsNone(self.platform.wsl_read_file(
            DISTRO, self.config_path()),
            "a config created by the kit is removed when it has no user keys")

    def test_repair_reapplies_the_recorded_default(self):
        self.assertEqual(self.install(set_default=True), 0)
        cfg = json.loads(self.installed_config())
        cfg.pop("model", None)
        self.platform.wsl_write_file(
            DISTRO, self.config_path(),
            (json.dumps(cfg, indent=2) + "\n").encode())
        self.new_manager()
        self.assertEqual(self.mgr.verb_repair(), 0)
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/flint-opencode:latest")


class TestWslconfig(ManagerCase):
    USER_FILE = (b"# my own settings\n[wsl2]\nmemory=32GB\n"
                 b"[experimental]\nautoProxy=true\n")

    def test_merge_preserves_user_lines_and_stays_single(self):
        profile = self.platform.user_profile_dir()
        (profile / ".wslconfig").write_bytes(self.USER_FILE)
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.install(), 0)
        data = (profile / ".wslconfig").read_bytes()
        text = data.decode("utf-8")
        self.assertIn("# my own settings", text)
        self.assertIn("memory=32GB", text)
        self.assertIn("[experimental]", text)
        self.assertIn("autoProxy=true", text)
        self.assertEqual(text.count(mgr.WSLCONFIG_BEGIN), 1)
        self.assertEqual(text.count(mgr.WSLCONFIG_END), 1)
        self.assertEqual(text.count("networkingMode=mirrored"), 1)
        begin = text.index(mgr.WSLCONFIG_BEGIN)
        self.assertGreater(begin, text.index("[wsl2]"))
        self.assertLess(begin, text.index("[experimental]"))

    def test_merge_replaces_a_competing_user_value_and_restores_it(self):
        profile = self.platform.user_profile_dir()
        (profile / ".wslconfig").write_bytes(
            b"[wsl2]\nnetworkingMode=nat\nmemory=16GB\n")
        self.assertEqual(self.install(), 0)
        text = (profile / ".wslconfig").read_bytes().decode("utf-8")
        self.assertNotIn("networkingMode=nat", text)
        self.assertEqual(text.count("networkingMode=mirrored"), 1)
        self.assertIn("memory=16GB", text)
        self.assertEqual(self.mgr.verb_uninstall(), 0)
        text = (profile / ".wslconfig").read_bytes().decode("utf-8")
        self.assertIn("networkingMode=nat", text)
        self.assertNotIn("local-models-kit managed", text)
        self.assertIn("memory=16GB", text)


class TestConfigSubstitution(ManagerCase):
    def contexts(self, cfg):
        out = {}
        for key, model in cfg["provider"]["ollama"]["models"].items():
            out[key] = (model["limit"]["context"], model["name"])
        return out

    def assert_config_shape(self, cfg, flint_ctx, flint_label):
        for pname, provider in cfg["provider"].items():
            self.assertEqual(sorted(provider["whitelist"]),
                             sorted(provider["models"].keys()),
                             f"{pname} whitelist must match its declared models")
            models = provider["models"]
            self.assertEqual(
                models["flint-opencode:latest"]["limit"]["context"], flint_ctx,
                f"{pname} Flint context")
            self.assertEqual(
                models["qwen-opencode:latest"]["limit"]["context"], 131072,
                f"{pname} Qwen context must stay at its ceiling")
        ctxs = self.contexts(cfg)
        self.assertEqual(ctxs["flint-opencode:latest"],
                         (flint_ctx, f"Flint 40B, context-pinned {flint_label}"))
        self.assertEqual(ctxs["qwen-opencode:latest"][0], 131072)
        self.assertIn("128K", ctxs["qwen-opencode:latest"][1])

    def test_default_131072(self):
        self.assertEqual(self.install(with_qwen=True), 0)
        cfg = json.loads(self.installed_config())
        self.assert_config_shape(cfg, 131072, "128K")
        self.assertEqual(
            self.platform.tags["flint-opencode:latest"]["num_ctx"], 131072)
        self.assertEqual(
            self.platform.tags["qwen-opencode:latest"]["num_ctx"], 131072)

    def test_flint_262144_qwen_held(self):
        self.assertEqual(self.install(with_qwen=True, num_ctx=262144), 0)
        cfg = json.loads(self.installed_config())
        self.assert_config_shape(cfg, 262144, "256K")
        self.assertEqual(
            self.platform.tags["flint-opencode:latest"]["num_ctx"], 262144)
        self.assertEqual(
            self.platform.tags["qwen-opencode:latest"]["num_ctx"], 131072)

    def test_num_ctx_above_flint_ceiling_is_refused(self):
        with self.assertRaises(mgr.StepError):
            self.install(num_ctx=524288)


class TestUninstall(ManagerCase):
    ORIGINAL = b'{"user": "mine", "custom": true}\n'

    def preseed_config(self):
        self.platform.wsl_write_file(DISTRO, self.config_path(), self.ORIGINAL)

    def test_uninstall_removes_kit_blocks_and_keeps_models(self):
        self.preseed_config()
        self.assertEqual(self.install(with_qwen=True), 0)
        self.assertNotEqual(self.installed_config(), self.ORIGINAL)
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertTrue(state["opencode_config"]["backup_path"])

        self.assertEqual(self.mgr.verb_uninstall(), 0)
        restored = self.platform.wsl_read_file(DISTRO, self.config_path())
        self.assertEqual(json.loads(restored), json.loads(self.ORIGINAL),
                         "uninstall must keep the user's keys and remove only the kit providers")
        self.assertIn("flint:latest", self.platform.tags)
        self.assertIn("qwen3:30b-a3b", self.platform.tags)
        self.assertEqual(self.platform.env, {},
                         "kit env vars are unset again (none pre-existed)")
        self.assertFalse((self.root / "state.json").exists())
        self.assertTrue(any("Kept: the pulled models" in l
                            for l in self.lines))

    def test_uninstall_with_remove_models_flag(self):
        self.assertEqual(self.install(with_qwen=True), 0)
        self.assertEqual(
            self.mgr.verb_uninstall(remove_models=True), 0)
        self.assertEqual(self.platform.tags, {})
        self.assertIn("flint", self.platform.removed)

    def test_uninstall_never_installed_is_a_noop(self):
        self.assertEqual(self.mgr.verb_uninstall(), 0)
        self.assertTrue(any("SKIP uninstall" in l for l in self.lines))
        self.assertEqual(self.platform.tags, {})
        self.assertEqual(self.platform.env, {})

    def test_uninstall_restores_a_preexisting_env_value(self):
        self.platform.env[mgr.ENV_MAX_LOADED] = "3"
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.platform.env[mgr.ENV_MAX_LOADED], "1")
        self.assertEqual(self.mgr.verb_uninstall(), 0)
        self.assertEqual(self.platform.env.get(mgr.ENV_MAX_LOADED), "3")


class TestOpenCodeL2(ManagerCase):
    """Regression coverage for the 2026-11-22 incident: L2 trusted
    a login shell's PATH, called a healthy OpenCode 2 install
    missing, and reinstalled it from the OpenCode 1 installer URL,
    downgrading it to a build that could not read its database.
    The rules under test: an existing canonical binary is never
    reinstalled over, a broken login PATH is repaired in
    ~/.profile, and the only installer command is the v2 one."""

    def profile_path(self):
        return f"{self.platform.home_in_wsl}/.profile"

    def curl_commands(self):
        return [argv for argv in self.platform.wsl_commands
                if any("curl" in str(a) for a in argv)]

    def test_existing_binary_broken_path_repairs_profile_no_installer(self):
        # The incident machine: OpenCode 2.0.26 at the canonical
        # path, interactive shells find it, cold login shells do not.
        self.platform.seed_opencode(DISTRO, "2.0.26", on_path=False)
        status, detail = self.mgr.check_l2()
        self.assertNotEqual(status, "ok")
        self.assertIn("2.0.26", detail)
        self.assertIn("cannot find", detail)

        self.assertEqual(self.install(), 0)
        self.assertEqual(self.curl_commands(), [],
                         "no installer may run over an existing binary")
        self.assertEqual(self.platform.opencode_binary[DISTRO], "2.0.26",
                         "the user's version is untouched")
        profile = self.platform.wsl_read_file(DISTRO, self.profile_path())
        self.assertIsNotNone(profile)
        text = profile.decode("utf-8")
        self.assertEqual(text.count(mgr.OPENCODE_PATH_BEGIN), 1)
        self.assertIn('export PATH="$HOME/.opencode/bin:$PATH"', text)
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertEqual(state["wsl"]["opencode_path_fix"], "~/.profile")
        self.assertNotIn("opencode_installed_by_kit", state["wsl"])
        self.assertEqual(state["wsl"]["opencode_version"], "2.0.26")
        status, _detail = self.mgr.check_l2()
        self.assertEqual(status, "ok")
        self.assert_doctor_healthy()

    def test_profile_fix_is_idempotent(self):
        self.platform.seed_opencode(DISTRO, "2.0.26", on_path=False)
        self.mgr.apply_l2()
        # Second apply: the PATH probe now answers, so it is a
        # no-op and writes nothing.
        profile_real = self.platform._map(DISTRO, self.profile_path())
        before = (profile_real.read_bytes(), profile_real.stat().st_mtime_ns)
        self.mgr.apply_l2()
        after = (profile_real.read_bytes(), profile_real.stat().st_mtime_ns)
        self.assertEqual(before, after)
        text = profile_real.read_bytes().decode("utf-8")
        self.assertEqual(text.count(mgr.OPENCODE_PATH_BEGIN), 1)
        self.assertEqual(self.curl_commands(), [])

    def test_profile_block_present_but_login_still_broken_fails_loudly(self):
        # The block is already in ~/.profile (written directly, so
        # the fake's PATH state does not move) yet login shells
        # still cannot find the binary: a shadowing ~/.bash_profile
        # is the real-world shape. Apply must fail with the precise
        # message, not fall back to an installer.
        self.platform.seed_opencode(DISTRO, "2.0.26", on_path=False)
        profile_real = self.platform._map(DISTRO, self.profile_path())
        profile_real.write_bytes(mgr.OPENCODE_PATH_BLOCK.encode("utf-8"))
        with self.assertRaises(mgr.StepError) as caught:
            self.mgr.apply_l2()
        self.assertIn("still", str(caught.exception))
        self.assertIn("bash_profile", str(caught.exception))
        self.assertEqual(self.curl_commands(), [])

    def test_no_binary_anywhere_installs_from_the_v2_url(self):
        self.assertEqual(self.install(), 0)
        installers = [argv for argv in self.platform.wsl_commands
                      if any("opencode.ai" in str(a) for a in argv)]
        self.assertEqual(
            installers,
            [["bash", "-lc",
              "curl -fsSL https://opencode.ai/v2/install | bash"]])
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertTrue(state["wsl"]["opencode_installed_by_kit"])
        self.assertEqual(state["wsl"]["opencode_version"], "2.0.26")

    def test_existing_binary_healthy_path_is_left_alone(self):
        self.platform.seed_opencode(DISTRO, "2.0.26", on_path=True)
        status, _detail = self.mgr.check_l2()
        self.assertEqual(status, "ok")
        self.assertEqual(self.install(), 0)
        self.assertTrue(any(l.startswith("SKIP L2 ") for l in self.lines),
                        self.lines)
        self.assertEqual(self.curl_commands(), [])
        self.assertIsNone(
            self.platform.wsl_read_file(DISTRO, self.profile_path()),
            "no .profile fix is written when PATH already works")

    def test_version_output_is_normalized(self):
        # OpenCode 2 answers --version as 'opencode v2.0.26'. The
        # kit records and reports the bare version; a live run
        # printed 'opencode opencode v2.0.26' before this
        # normalization existed.
        self.platform.seed_opencode(DISTRO, "opencode v2.0.26",
                                    on_path=True)
        status, detail = self.mgr.check_l2()
        self.assertEqual(status, "ok")
        self.assertIn("opencode 2.0.26", detail)
        self.assertNotIn("opencode opencode", detail)
        self.assertNotIn("v2.0.26", detail)

    def test_binary_file_present_but_silent_is_never_replaced(self):
        # A binary file at the canonical path that does not answer
        # --version (corrupt, or caught mid-update). The standing
        # standing rule: never, under any circumstances, downgrade
        # or replace an installed OpenCode. The file's presence is
        # an install's presence: drifted, apply refuses, and no
        # installer command is ever issued.
        target = self.platform._map(
            DISTRO, f"{self.platform.home_in_wsl}/.opencode/bin/opencode")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"fake opencode binary\n")
        status, detail = self.mgr.check_l2()
        self.assertEqual(status, "drifted")
        self.assertIn("will not replace", detail)
        with self.assertRaises(mgr.StepError) as caught:
            self.mgr.apply_l2()
        self.assertIn("never replaces or downgrades",
                      str(caught.exception))
        self.assertEqual(self.curl_commands(), [])

    def test_opencode_on_path_without_canonical_binary_is_ok(self):
        self.platform.seed_opencode(DISTRO, "9.9.9", on_path=True,
                                    canonical=False)
        status, detail = self.mgr.check_l2()
        self.assertEqual(status, "ok")
        self.assertIn("9.9.9", detail)
        self.assertEqual(self.install(), 0)
        self.assertEqual(self.curl_commands(), [],
                         "an install found on PATH is the user's to keep")


class TestDefaultChoices(ManagerCase):
    """The kit's default install is the full stack (maintainer
    rulings, 2026-11-22): Flint, Qwen, and ComfyUI, and the
    opt-outs are the --no-* flags (the --without-* spellings are
    gone). Explicit flags beat recorded state in both directions:
    a recorded opt-out is exactly why the --with-* flags remain."""

    def test_bare_choices_are_the_full_stack(self):
        choices = self.mgr.resolve_choices()
        self.assertTrue(choices["with_flint"])
        self.assertTrue(choices["with_qwen"])
        self.assertTrue(choices["with_comfyui"])
        self.assertFalse(choices["set_default"])
        # Qwen4 is opt-in, unlike the full-stack models.
        self.assertFalse(choices["with_qwen4"])
        self.assertEqual(choices["qwen4_num_ctx"], 131072)
        # Glimmer is opt-in too.
        self.assertFalse(choices["with_glimmer"])
        self.assertEqual(choices["glimmer_num_ctx"], 131072)
        # Spark is opt-in too.
        self.assertFalse(choices["with_spark"])
        self.assertEqual(choices["spark_num_ctx"], 131072)

    def test_qwen4_opt_in_by_flag_and_env(self):
        self.assertTrue(
            self.mgr.resolve_choices(with_qwen4=True)["with_qwen4"])
        with mock.patch.dict(os.environ, {"WITH_QWEN4": "1"}):
            self.assertTrue(
                self.new_manager().resolve_choices()["with_qwen4"])
        self.assertFalse(
            self.new_manager().resolve_choices(with_qwen4=False)["with_qwen4"])

    def test_glimmer_opt_in_by_flag_and_env(self):
        self.assertTrue(
            self.mgr.resolve_choices(with_glimmer=True)["with_glimmer"])
        with mock.patch.dict(os.environ, {"WITH_GLIMMER": "1"}):
            self.assertTrue(
                self.new_manager().resolve_choices()["with_glimmer"])
        self.assertFalse(
            self.new_manager().resolve_choices(
                with_glimmer=False)["with_glimmer"])

    def test_spark_opt_in_by_flag_and_env(self):
        self.assertTrue(
            self.mgr.resolve_choices(with_spark=True)["with_spark"])
        with mock.patch.dict(os.environ, {"WITH_SPARK": "1"}):
            self.assertTrue(
                self.new_manager().resolve_choices()["with_spark"])
        self.assertFalse(
            self.new_manager().resolve_choices(
                with_spark=False)["with_spark"])

    def test_no_model_at_all_is_refused_and_names_spark(self):
        # The guard behind the spark-only install: opting every model
        # out, Spark included, is an error that names the way back in.
        with self.assertRaises(mgr.StepError) as ctx:
            self.mgr.resolve_choices(with_flint=False, with_qwen=False,
                                     with_qwen4=False, with_glimmer=False,
                                     with_spark=False)
        self.assertIn("--with-spark", str(ctx.exception))

    def test_set_default_is_recorded_as_an_opt_in(self):
        self.assertTrue(self.mgr.resolve_choices(set_default=True)["set_default"])
        self.mgr.save_state()
        self.assertTrue(self.new_manager().resolve_choices()["set_default"])
        self.assertFalse(self.new_manager().resolve_choices(
            set_default=False)["set_default"])

    def test_flag_opt_outs_win_over_the_default(self):
        # A fresh manager per assertion: resolve_choices records
        # its result, so sequential opt-outs on one manager would
        # accumulate (and two model opt-outs together are an error).
        self.assertFalse(
            self.mgr.resolve_choices(with_flint=False)["with_flint"])
        self.assertFalse(
            self.new_manager().resolve_choices(with_qwen=False)["with_qwen"])
        self.assertFalse(self.new_manager().resolve_choices(
            with_comfyui=False)["with_comfyui"])

    def test_no_flags_beat_a_recorded_true(self):
        self.mgr.resolve_choices()
        self.mgr.save_state()
        self.assertFalse(
            self.new_manager().resolve_choices(with_flint=False)["with_flint"])
        self.assertFalse(
            self.new_manager().resolve_choices(with_qwen=False)["with_qwen"])
        self.assertFalse(self.new_manager().resolve_choices(
            with_comfyui=False)["with_comfyui"])

    def test_with_flags_beat_a_recorded_false(self):
        self.mgr.resolve_choices(with_qwen=False)
        self.mgr.save_state()
        self.assertTrue(
            self.new_manager().resolve_choices(with_qwen=True)["with_qwen"])

        self.mgr.resolve_choices(with_flint=False, with_qwen=True)
        self.mgr.save_state()
        self.assertTrue(
            self.new_manager().resolve_choices(with_flint=True)["with_flint"])

        self.mgr.resolve_choices(with_comfyui=False)
        self.mgr.save_state()
        self.assertTrue(self.new_manager().resolve_choices(
            with_comfyui=True)["with_comfyui"])

    def test_recorded_opt_out_wins_over_the_default(self):
        self.mgr.resolve_choices(with_qwen=False, with_comfyui=False)
        self.mgr.save_state()
        choices = self.new_manager().resolve_choices()
        self.assertFalse(choices["with_qwen"])
        self.assertFalse(choices["with_comfyui"])

    def test_env_opt_outs_win_over_the_default(self):
        # One model at a time: env-opting both models out together
        # is the both-models-out error, tested separately below.
        with mock.patch.dict(os.environ, {"WITH_FLINT": "0",
                                          "WITH_COMFYUI": "0"}):
            choices = self.mgr.resolve_choices()
        self.assertFalse(choices["with_flint"])
        self.assertFalse(choices["with_comfyui"])
        self.assertTrue(choices["with_qwen"])
        with mock.patch.dict(os.environ, {"WITH_QWEN": "0"}):
            choices = self.new_manager().resolve_choices()
        self.assertFalse(choices["with_qwen"])
        self.assertTrue(choices["with_flint"])

    def test_both_models_out_is_an_error(self):
        with self.assertRaises(mgr.StepError) as caught:
            self.mgr.resolve_choices(with_flint=False, with_qwen=False)
        self.assertIn("--no-flint", str(caught.exception))
        self.assertIn("--no-qwen", str(caught.exception))

    def test_recorded_opt_out_plus_flag_reaches_both_models_out(self):
        self.mgr.resolve_choices(with_qwen=False)
        self.mgr.save_state()
        with self.assertRaises(mgr.StepError):
            self.new_manager().resolve_choices(with_flint=False)


class TestRenderConfigChoices(ManagerCase):
    """The rendered config advertises only the chosen models, in
    both providers, and ships no default unless asked."""

    def test_flint_out_removes_flint_everywhere(self):
        cfg = json.loads(mgr.render_config(131072, with_flint=False))
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertFalse(any(k.startswith("flint")
                                 for k in provider["models"]))
            self.assertFalse(any(k.startswith("flint")
                                 for k in provider["whitelist"]))
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))
            qwen = provider["models"]["qwen-opencode:latest"]
            self.assertEqual(qwen["limit"]["context"], 131072)

    def test_qwen_out_removes_qwen_everywhere(self):
        cfg = json.loads(mgr.render_config(131072, with_qwen=False))
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertFalse(any(k.startswith("qwen")
                                 for k in provider["models"]))
            self.assertFalse(any(k.startswith("qwen")
                                 for k in provider["whitelist"]))
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))
            self.assertIn("flint-opencode:latest", provider["models"])

    def test_qwen4_out_by_default_removes_qwen4_everywhere(self):
        cfg = json.loads(mgr.render_config(131072))
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertFalse(any(k.startswith("qwen4")
                                 for k in provider["models"]))
            self.assertFalse(any(k.startswith("qwen4")
                                 for k in provider["whitelist"]))
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))
            self.assertIn("qwen-opencode:latest", provider["models"])

    def test_qwen4_in_adds_it_to_both_providers_at_its_pin(self):
        cfg = json.loads(mgr.render_config(262144, with_qwen4=True))
        for provider in cfg["provider"].values():
            qwen4 = provider["models"]["qwen4-opencode:latest"]
            self.assertEqual(qwen4["limit"]["context"], 131072)
            self.assertEqual(qwen4["limit"]["output"], 32768)
            self.assertTrue(qwen4["tool_call"])
            self.assertIn("qwen4-opencode:latest", provider["whitelist"])

    def test_glimmer_out_by_default_removes_glimmer_everywhere(self):
        cfg = json.loads(mgr.render_config(131072))
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertFalse(any(k.startswith("glimmer")
                                 for k in provider["models"]))
            self.assertFalse(any(k.startswith("glimmer")
                                 for k in provider["whitelist"]))
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))
            self.assertIn("qwen-opencode:latest", provider["models"])

    def test_glimmer_in_adds_it_to_both_providers_at_its_pin(self):
        cfg = json.loads(mgr.render_config(262144, with_glimmer=True))
        for provider in cfg["provider"].values():
            glimmer = provider["models"]["glimmer-opencode:latest"]
            self.assertEqual(glimmer["limit"]["context"], 131072)
            self.assertEqual(glimmer["limit"]["output"], 32768)
            self.assertTrue(glimmer["tool_call"])
            self.assertIn("glimmer-opencode:latest",
                          provider["whitelist"])

    def test_spark_out_by_default_removes_spark_everywhere(self):
        cfg = json.loads(mgr.render_config(131072))
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertNotIn("spark-opencode:latest", provider["models"])
            self.assertNotIn("spark-opencode:latest",
                             provider["whitelist"])
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))
            self.assertIn("qwen-opencode:latest", provider["models"])

    def test_spark_in_adds_it_to_both_providers_at_its_pin(self):
        cfg = json.loads(mgr.render_config(262144, with_spark=True))
        for pname, provider in cfg["provider"].items():
            spark = provider["models"]["spark-opencode:latest"]
            self.assertEqual(spark["limit"]["context"], 131072)
            self.assertEqual(spark["limit"]["output"], 32768)
            self.assertTrue(spark["tool_call"])
            self.assertIn("spark-opencode:latest",
                          provider["whitelist"])
            want_name = "Spark-X2.6 4B, context-pinned 128K"
            if pname == "headroom":
                want_name += ", via Headroom"
            self.assertEqual(spark["name"], want_name)

    def test_qwen_out_with_qwen4_in_keeps_only_qwen4(self):
        # The prefix trap: "qwen4-opencode" starts with "qwen", so
        # opting Qwen3 out must not drag Qwen4 out with it, and the
        # reverse must hold too (covered by the default render test).
        cfg = json.loads(mgr.render_config(131072, with_qwen=False,
                                           with_qwen4=True))
        for provider in cfg["provider"].values():
            self.assertNotIn("qwen-opencode:latest", provider["models"])
            self.assertIn("qwen4-opencode:latest", provider["models"])
            self.assertEqual(provider["whitelist"],
                             list(provider["models"].keys()))

    def test_flint_out_keeps_qwen_at_its_own_pin(self):
        cfg = json.loads(mgr.render_config(262144, with_flint=False))
        for provider in cfg["provider"].values():
            qwen = provider["models"]["qwen-opencode:latest"]
            self.assertEqual(qwen["limit"]["context"], 131072)

    def test_set_default_inserts_the_first_chosen_variant(self):
        flint = json.loads(mgr.render_config(131072, set_default=True))
        self.assertEqual(flint["model"], "ollama/flint-opencode:latest")
        qwen = json.loads(mgr.render_config(131072, with_flint=False,
                                            set_default=True))
        self.assertEqual(qwen["model"], "ollama/qwen-opencode:latest")
        qwen4 = json.loads(mgr.render_config(
            131072, with_flint=False, with_qwen=False, with_qwen4=True,
            set_default=True))
        self.assertEqual(qwen4["model"], "ollama/qwen4-opencode:latest")
        glimmer = json.loads(mgr.render_config(
            131072, with_flint=False, with_qwen=False, with_glimmer=True,
            set_default=True))
        self.assertEqual(glimmer["model"],
                         "ollama/glimmer-opencode:latest")
        spark = json.loads(mgr.render_config(
            131072, with_flint=False, with_qwen=False, with_spark=True,
            set_default=True))
        self.assertEqual(spark["model"],
                         "ollama/spark-opencode:latest")
        # Primary order is unchanged when the opt-ins join a fuller
        # install: Flint still wins, and Glimmer still beats Spark.
        glimmer_spark = json.loads(mgr.render_config(
            131072, with_flint=False, with_qwen=False, with_glimmer=True,
            with_spark=True, set_default=True))
        self.assertEqual(glimmer_spark["model"],
                         "ollama/glimmer-opencode:latest")
        full = json.loads(mgr.render_config(
            131072, with_qwen4=True, with_glimmer=True, with_spark=True,
            set_default=True))
        self.assertEqual(full["model"], "ollama/flint-opencode:latest")


class TestNoFlintInstall(ManagerCase):
    def test_install_without_flint_runs_on_qwen_only(self):
        self.assertEqual(self.install(with_flint=False), 0)
        self.assertEqual(self.platform.pulled, ["qwen3:30b-a3b"])
        self.assertEqual(self.platform.created, ["qwen-opencode"])
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertFalse(any(k.startswith("flint")
                                 for k in provider["models"]))
            self.assertFalse(any(k.startswith("flint")
                                 for k in provider["whitelist"]))
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertFalse(state["choices"]["with_flint"])
        self.assertTrue(state["choices"]["with_qwen"])


class TestQwen4Install(ManagerCase):
    def test_install_with_qwen4_pulls_and_builds_it(self):
        self.assertEqual(self.install(with_qwen4=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["flint", "qwen3:30b-a3b", "qwen4"])
        self.assertEqual(self.platform.created,
                         ["flint-opencode", "qwen-opencode", "qwen4-opencode"])
        self.assertEqual(
            self.platform.tags["qwen4-opencode:latest"]["num_ctx"], 131072)
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        for provider in cfg["provider"].values():
            qwen4 = provider["models"]["qwen4-opencode:latest"]
            self.assertEqual(qwen4["limit"],
                             {"context": 131072, "output": 32768})
            self.assertIn("qwen4-opencode:latest", provider["whitelist"])
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertTrue(state["choices"]["with_qwen4"])

    def test_pull_announces_itself_and_heartbeats(self):
        # A captured-output pull must not look like a hang: the start
        # line names the model and size, and a heartbeat reports
        # elapsed time while the pull is still running.
        self.mgr.pull_heartbeat_seconds = 0.05
        real_run = self.platform.run

        def slow_pull(argv, timeout=None, input_bytes=None):
            if [str(a) for a in argv[:2]] == ["ollama", "pull"]:
                time.sleep(0.3)
            return real_run(argv, timeout=timeout,
                            input_bytes=input_bytes)

        self.platform.run = slow_pull
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_qwen4=True), 0)
        self.assertTrue(any(l.startswith("W4 pulling qwen4")
                            and "37 GB" in l for l in self.lines),
                        self.lines)
        self.assertTrue(any(l.startswith("W4 still pulling qwen4")
                            for l in self.lines), self.lines)

    def test_qwen4_only_install_is_valid(self):
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_qwen4=True, set_default=True), 0)
        self.assertEqual(self.platform.pulled, ["qwen4"])
        self.assertEqual(self.platform.created, ["qwen4-opencode"])
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/qwen4-opencode:latest")
        for provider in cfg["provider"].values():
            self.assertEqual(list(provider["models"].keys()),
                             ["qwen4-opencode:latest"])
            self.assertEqual(provider["whitelist"],
                             ["qwen4-opencode:latest"])


class TestGlimmerInstall(ManagerCase):
    def setUp(self):
        super().setUp()
        # Glimmer needs Ollama 0.40.25 or newer.
        self.platform.ollama_version = (0, 40, 25)

    def test_install_with_glimmer_pulls_and_builds_it(self):
        self.assertEqual(self.install(with_glimmer=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["flint", "qwen3:30b-a3b", "muse-glimmer-1.5"])
        self.assertEqual(self.platform.created,
                         ["flint-opencode", "qwen-opencode",
                          "glimmer-opencode"])
        self.assertEqual(
            self.platform.tags["glimmer-opencode:latest"]["num_ctx"],
            131072)
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            glimmer = provider["models"]["glimmer-opencode:latest"]
            self.assertEqual(glimmer["limit"],
                             {"context": 131072, "output": 32768})
            self.assertIn("glimmer-opencode:latest",
                          provider["whitelist"])
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertTrue(state["choices"]["with_glimmer"])

    def test_glimmer_only_install_is_valid(self):
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_glimmer=True,
                                      set_default=True), 0)
        self.assertEqual(self.platform.pulled, ["muse-glimmer-1.5"])
        self.assertEqual(self.platform.created, ["glimmer-opencode"])
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/glimmer-opencode:latest")
        for provider in cfg["provider"].values():
            self.assertEqual(list(provider["models"].keys()),
                             ["glimmer-opencode:latest"])
            self.assertEqual(provider["whitelist"],
                             ["glimmer-opencode:latest"])

    def test_glimmer_with_qwen4_and_no_default_stack(self):
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_qwen4=True,
                                      with_glimmer=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["qwen4", "muse-glimmer-1.5"])
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertEqual(sorted(provider["models"].keys()),
                             ["glimmer-opencode:latest",
                              "qwen4-opencode:latest"])

    def test_old_ollama_blocks_install_at_w1(self):
        # The kit targets Ollama 0.40.25 for every install. W1 tries
        # the winget upgrade path; when the version is still below
        # the floor afterwards, the install stops with the floor
        # named instead of pulling models on an old runtime.
        self.platform.ollama_installed = True
        self.platform.server_running = True
        self.platform.ollama_version = (0, 40, 24)
        with self.assertRaises(mgr.StepError) as ctx:
            self.install(with_glimmer=True)
        self.assertIn("0.40.25", str(ctx.exception))
        self.assertEqual(self.platform.pulled, [])

    def test_old_ollama_blocks_default_install_too(self):
        # The floor is the kit target, not a Glimmer-only gate.
        self.platform.ollama_installed = True
        self.platform.server_running = True
        self.platform.ollama_version = (0, 40, 24)
        with self.assertRaises(mgr.StepError):
            self.install()
        self.assertEqual(self.platform.pulled, [])

    def test_doctor_fails_w1_when_ollama_old(self):
        self.assertEqual(self.install(with_glimmer=True), 0)
        self.platform.ollama_version = (0, 40, 24)
        items = self.new_manager().doctor_items()
        w1 = [i for i in items if i["name"] == "W1 ollama"][0]
        self.assertEqual(w1["status"], "FAIL")
        self.assertIn("0.40.25", w1["detail"])

    def test_preflight_budgets_glimmer_only_when_missing(self):
        # Flint and Qwen already on disk, Glimmer the only new pull:
        # the budget is Glimmer plus spare (29 GB).
        self.platform.ollama_installed = True
        self.platform.server_running = True
        self.platform.tags = {"flint:latest": {"num_ctx": None},
                              "qwen3:30b-a3b": {"num_ctx": None}}
        self.platform.free_bytes = 25_000_000_000
        self.assertEqual(self.install(with_glimmer=True), 1)
        self.assertTrue(any("Disk space" in l and "29 GB needed" in l
                            and "muse-glimmer-1.5" in l
                            for l in self.lines), self.lines)
        self.platform.free_bytes = 35_000_000_000
        self.new_manager()
        self.assertEqual(self.install(with_glimmer=True), 0)
        self.assertEqual(self.platform.pulled, ["muse-glimmer-1.5"])


class TestSparkInstall(ManagerCase):
    def test_install_with_spark_pulls_and_builds_it(self):
        self.assertEqual(self.install(with_spark=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["flint", "qwen3:30b-a3b",
                          "SparkLLM/Spark-X2.6-4B:q8_0"])
        self.assertEqual(self.platform.created,
                         ["flint-opencode", "qwen-opencode",
                          "spark-opencode"])
        self.assertEqual(
            self.platform.tags["spark-opencode:latest"]["num_ctx"],
            131072)
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            spark = provider["models"]["spark-opencode:latest"]
            self.assertEqual(spark["limit"],
                             {"context": 131072, "output": 32768})
            self.assertIn("spark-opencode:latest",
                          provider["whitelist"])
        state = json.loads((self.root / "state.json").read_bytes())
        self.assertTrue(state["choices"]["with_spark"])

    def test_spark_only_install_is_valid(self):
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_spark=True,
                                      set_default=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["SparkLLM/Spark-X2.6-4B:q8_0"])
        self.assertEqual(self.platform.created, ["spark-opencode"])
        self.assert_doctor_healthy()
        cfg = json.loads(self.installed_config())
        self.assertEqual(cfg["model"], "ollama/spark-opencode:latest")
        for provider in cfg["provider"].values():
            self.assertEqual(list(provider["models"].keys()),
                             ["spark-opencode:latest"])
            self.assertEqual(provider["whitelist"],
                             ["spark-opencode:latest"])

    def test_spark_with_glimmer_and_no_default_stack(self):
        self.assertEqual(self.install(with_flint=False, with_qwen=False,
                                      with_glimmer=True,
                                      with_spark=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["muse-glimmer-1.5",
                          "SparkLLM/Spark-X2.6-4B:q8_0"])
        cfg = json.loads(self.installed_config())
        self.assertNotIn("model", cfg)
        for provider in cfg["provider"].values():
            self.assertEqual(sorted(provider["models"].keys()),
                             ["glimmer-opencode:latest",
                              "spark-opencode:latest"])

    def test_spark_choice_round_trips_through_state(self):
        self.assertEqual(self.install(with_spark=True), 0)
        # A later bare install resumes the recorded shape: Spark
        # stays in without the flag being repeated.
        choices = self.new_manager().resolve_choices()
        self.assertTrue(choices["with_spark"])
        self.assertEqual(choices["spark_num_ctx"], 131072)
        # And --no-spark is the recorded way back out.
        choices = self.new_manager().resolve_choices(with_spark=False)
        self.assertFalse(choices["with_spark"])
        self.mgr.save_state()  # verb_install persists the resolved shape
        self.assertFalse(
            self.new_manager().resolve_choices()["with_spark"])

    def test_preflight_budgets_spark_only_when_missing(self):
        # Flint and Qwen already on disk, Spark the only new pull:
        # the budget is Spark q8_0 plus spare (about 14.4 GB).
        self.platform.ollama_installed = True
        self.platform.server_running = True
        self.platform.tags = {"flint:latest": {"num_ctx": None},
                              "qwen3:30b-a3b": {"num_ctx": None}}
        self.platform.free_bytes = 12_000_000_000
        self.assertEqual(self.install(with_spark=True), 1)
        self.assertTrue(any("Disk space" in l and "14 GB needed" in l
                            and "SparkLLM/Spark-X2.6-4B:q8_0" in l
                            for l in self.lines), self.lines)
        self.platform.free_bytes = 16_000_000_000
        self.new_manager()
        self.assertEqual(self.install(with_spark=True), 0)
        self.assertEqual(self.platform.pulled,
                         ["SparkLLM/Spark-X2.6-4B:q8_0"])


class TestStubsAndCli(ManagerCase):
    def test_update_is_an_honest_stub(self):
        self.assertEqual(self.mgr.verb_update(), 0)
        joined = "\n".join(self.lines)
        self.assertIn("not implemented yet", joined)
        self.assertIn("releases", joined)

    def test_plan_prints_the_step_inventory(self):
        lines = []
        mgr.print_plan(out=lines.append)
        joined = "\n".join(lines)
        for step_id in mgr.STEP_ORDER:
            self.assertIn(step_id, joined)

    def test_real_verbs_refuse_off_windows(self):
        if sys.platform == "win32":
            self.skipTest("the refusal only applies off Windows")
        self.assertEqual(mgr.main(["doctor", "--root", str(self.root)]), 2)
        self.assertEqual(mgr.main(["install", "--plan"]), 0)


class TestTemplates(ManagerCase):
    def test_embedded_templates_match_the_repo_files(self):
        # .gitattributes pins LF checkouts; the replace keeps the
        # guard honest on a clone made before it, where a Windows
        # checkout may already carry CRLF in the working tree.
        def repo_text(rel):
            return (REPO_ROOT / rel).read_bytes().decode("utf-8") \
                .replace("\r\n", "\n")
        flint = repo_text("models/Modelfile.flint-opencode")
        qwen = repo_text("models/Modelfile.qwen-opencode")
        qwen4 = repo_text("models/Modelfile.qwen4-opencode")
        glimmer = repo_text("models/Modelfile.glimmer-opencode")
        spark = repo_text("models/Modelfile.spark-opencode")
        config = repo_text("config/opencode.json")
        self.assertEqual(mgr.FLINT_MODELF_TEMPLATE, flint)
        self.assertEqual(mgr.QWEN_MODELF_TEMPLATE, qwen)
        self.assertEqual(mgr.QWEN4_MODELF_TEMPLATE, qwen4)
        self.assertEqual(mgr.GLIMMER_MODELF_TEMPLATE, glimmer)
        self.assertEqual(mgr.SPARK_MODELF_TEMPLATE, spark)
        self.assertEqual(mgr.CONFIG_TEMPLATE_JSON, config)

    def test_rendered_default_config_matches_the_repo_template(self):
        repo_cfg = json.loads((REPO_ROOT / "config" / "opencode.json")
                              .read_bytes())
        # The shipped template is the full config including the
        # opt-in Qwen4, Glimmer, and Spark, so full parity needs all
        # three opt-ins; the default render omits them.
        rendered = json.loads(mgr.render_config(
            131072, with_qwen4=True, with_glimmer=True, with_spark=True))
        self.assertEqual(rendered, repo_cfg)


if __name__ == "__main__":
    unittest.main()
