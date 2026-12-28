"""Every calendar agent can read Littlebird, none is given a tool that writes to it."""
import glob
import json
import os
import re
import sys
import unittest

PLUGIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import guard  # noqa: E402


def read(*parts):
    with open(os.path.join(PLUGIN, *parts), encoding="utf-8") as fh:
        return fh.read()


class LittlebirdTest(unittest.TestCase):
    def test_every_agent_can_search_it_and_only_read(self):
        agents = glob.glob(os.path.join(PLUGIN, "agents", "*.md"))
        self.assertEqual(len(agents), 8)
        for path in agents:
            text = read(path)
            tools = re.search(r"^tools: (.*)$", text, re.M).group(1).split(", ")
            mine = [t for t in tools if "littlebird" in t.lower()]
            for server in ("Littlebird_MCP", "Littlebird-MCP"):
                self.assertIn("mcp__%s__search_user_context" % server, mine, path)
            for tool in mine:
                self.assertIn(tool.lower().split("__", 2)[-1], guard.LITTLEBIRD_READ, path)
            self.assertIn("references/littlebird.md", text, path)

    def test_the_hook_sees_littlebird_calls(self):
        pre = json.loads(read("hooks", "hooks.json"))["hooks"]["PreToolUse"]
        for tool in ("mcp__Littlebird_MCP__ingest", "mcp__Littlebird-MCP__ingest"):
            self.assertTrue(any(re.fullmatch(h["matcher"], tool) for h in pre), tool)

    def test_every_run_checks_it_before_the_agents_start(self):
        run = read("skills", "run", "SKILL.md")
        self.assertLess(run.index("3a. **Check Littlebird**"), run.index("4. **Dispatch agents**"))
        self.assertIn("Littlebird", read("skills", "calendar-sop", "SKILL.md"))
        self.assertIn("put it in `seen`", run)


if __name__ == "__main__":
    unittest.main()
