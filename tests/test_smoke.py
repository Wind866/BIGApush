"""BIGApush 工程健康回归测试（纯标准库，不导入业务模块，不联网）。"""
from __future__ import annotations

import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".pytest_cache"}


def read(path: str) -> str:
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        return fh.read()


def parse_plan() -> list[dict]:
    """从 worker.js 里解析出唯一的档期表 PLAN。"""
    src = read(os.path.join("cloudflare", "worker.js"))
    body = src.split("const PLAN = [", 1)[1].split("\n];", 1)[0]
    slots = []
    for block in re.findall(r"\{(.*?)\}", body, re.S):
        at = re.search(r'at:\s*"(\d{2}:\d{2})"', block)
        name = re.search(r'name:\s*"([^"]+)"', block)
        days = re.search(r"days:\s*([^,\n]+)", block)
        targets = re.search(r"targets:\s*\[([^\]]*)\]", block, re.S)
        if not (at and name and days and targets):
            continue
        slots.append({
            "at": at.group(1),
            "name": name.group(1),
            "days": days.group(1).strip().strip('"').strip("'"),
            "targets": re.findall(r'"([^"]+)"', targets.group(1)),
        })
    return slots


class TestPythonSyntax(unittest.TestCase):
    """任何 .py 有语法错误都必须让 CI 变红（此前 f-string 缺引号无人发现）。"""

    def test_every_python_file_compiles(self):
        broken = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for filename in filenames:
                if not filename.endswith(".py"):
                    continue
                path = os.path.join(dirpath, filename)
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    source = fh.read()
                try:
                    compile(source, path, "exec")
                except SyntaxError as exc:
                    broken.append(f"{os.path.relpath(path, ROOT)}:{exc.lineno} {exc.msg}")
        self.assertEqual(broken, [], "存在语法错误：\n" + "\n".join(broken))


class TestWorkerPlan(unittest.TestCase):
    def test_expected_unique_slots(self):
        # 「档期对账」纳入 PLAN 后是 10 档；2026-11-16 下线 limit-up-relay 中午 12:33
        # 盘中快照档后为 9 档；同日接入 astock-screener 20:33 档后恢复为 10 档；
        # 2026-11-22 新增 youzi-radar 19:16「游资动向日报」档后为 11 档。
        # 这条断言防的是「档期被意外删掉」，不是把数字当成目标；
        # 新增或下线档期时请同步 cloudflare/README.md 的档期表。
        plan = parse_plan()
        self.assertEqual(len(plan), 11, f"档期数量应为 11，实际 {len(plan)}")
        times = [s["at"] for s in plan]
        self.assertEqual(len(times), len(set(times)), "档期时间有重复")

    def test_every_slot_has_target(self):
        for slot in parse_plan():
            self.assertTrue(slot["targets"], f"{slot['at']} 没有目标 workflow")

    def test_days_values_are_valid(self):
        for slot in parse_plan():
            self.assertIn(slot["days"], {"all", "weekday", "1", "2"},
                          f"{slot['at']} 的 days 非法：{slot['days']}")

    def test_local_workflow_files_exist(self):
        """PLAN 里指向 BIGApush 的 workflow 文件必须真实存在。"""
        for slot in parse_plan():
            for target in slot["targets"]:
                repo, workflow = target.split("/", 1)
                if repo != "BIGApush":
                    continue
                self.assertTrue(
                    os.path.exists(os.path.join(ROOT, ".github", "workflows", workflow)),
                    f"档期 {slot['at']} 指向不存在的 {target}",
                )

    def test_readme_lists_every_slot(self):
        readme = read(os.path.join("cloudflare", "README.md"))
        for slot in parse_plan():
            self.assertIn(slot["at"], readme, f"README 档期表缺少 {slot['at']}")

    def test_workflows_accept_dispatch(self):
        """Worker 靠 workflow_dispatch 触发，每个目标 workflow 都必须声明它。"""
        for slot in parse_plan():
            for target in slot["targets"]:
                repo, workflow = target.split("/", 1)
                if repo != "BIGApush":
                    continue
                with self.subTest(target=target):
                    self.assertIn(
                        "workflow_dispatch",
                        read(os.path.join(".github", "workflows", workflow)),
                        f"{target} 缺少 workflow_dispatch",
                    )


class TestSchedulerReliability(unittest.TestCase):
    def test_scheduled_uses_cron_time_not_wall_clock(self):
        """Date.now() 跨分钟会精确错过 HH:MM 档期，必须用 event.scheduledTime。"""
        src = read(os.path.join("cloudflare", "worker.js"))
        scheduled = src.split("async scheduled(", 1)[1].split("async fetch(", 1)[0]
        self.assertIn("event.scheduledTime", scheduled)
        self.assertNotIn("beijingNow(Date.now())", scheduled)
        # /test 手动自测用当前钟点是合理的，不做限制

    def test_catch_up_exists(self):
        src = read(os.path.join("cloudflare", "worker.js"))
        self.assertIn("catchUp(env, bj)", src)

    def test_health_exposes_build(self):
        """线上 Worker 与仓库版本不一致过，/health 必须能报出版本号。"""
        src = read(os.path.join("cloudflare", "worker.js"))
        self.assertIn("build: BUILD", src)

    def test_schedule_audit_runs_every_day(self):
        """PLAN 含 days: all 档期（08:13 / 21:53 周末也推），对账不能只跑工作日。"""
        src = read(os.path.join(".github", "workflows", "schedule-audit.yml"))
        cron = re.search(r"cron:\s*'([^']+)'", src)
        self.assertIsNotNone(cron, "档期对账工作流缺少 cron")
        self.assertNotIn(
            "1-5", cron.group(1),
            "档期对账限工作日会漏掉周末的 days: all 档期，周末漏跑无人发现",
        )


class TestRepoHygiene(unittest.TestCase):
    def test_gitignore_allows_tests(self):
        gitignore = read(".gitignore")
        for line in gitignore.splitlines():
            stripped = line.strip()
            if stripped.startswith("test_") or stripped in ("tests/", "tests"):
                self.fail(f".gitignore 会吞掉测试文件：{stripped}")

    def test_no_real_webhook_committed(self):
        """真实飞书 webhook 一旦入库就等于把「往你群里发消息」的权限公开了。

        仓库历史上真出过这件事（README 顶部至今留着处理说明）。当时唯一的防线是
        「记得别写进去」——而 config/config.yaml 是**入库文件**，.gitignore 对它
        根本不生效，于是一条本地调试用的真 webhook 很容易被顺手提交。

        这里改成硬门禁：扫描仓库里所有会被提交的文本文件，出现形如真实 webhook /
        GitHub token / AWS key 的串就让 CI 变红。占位符（xxxxx、<你的域名>）不算。
        """
        suspects = [
            re.compile(r"open\.feishu\.cn/open-apis/bot/v2/hook/([A-Za-z0-9-]{12,})"),
            re.compile(r"\bghp_[A-Za-z0-9]{30,}"),
            re.compile(r"\bgithub_pat_[A-Za-z0-9_]{30,}"),
            re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        ]
        text_ext = {".py", ".js", ".mjs", ".json", ".yaml", ".yml", ".md", ".txt",
                    ".html", ".css", ".bat", ".sh", ".sql", ".template"}
        hits = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                if os.path.splitext(name)[1].lower() not in text_ext:
                    continue
                path = os.path.join(dirpath, name)
                try:
                    with open(path, encoding="utf-8", errors="ignore") as fh:
                        content = fh.read()
                except OSError:
                    continue
                for pattern in suspects:
                    for match in pattern.finditer(content):
                        token = match.group(1) if match.groups() else match.group(0)
                        # 全 x / 全是同一字符 = 文档里的占位符
                        if len(set(token.lower())) <= 2:
                            continue
                        rel = os.path.relpath(path, ROOT).replace("\\", "/")
                        hits.append(f"{rel}: {token[:8]}…")
        self.assertEqual(hits, [], "检测到疑似真实密钥，请改用环境变量 / Secrets：" + "; ".join(hits))


if __name__ == "__main__":
    unittest.main()
