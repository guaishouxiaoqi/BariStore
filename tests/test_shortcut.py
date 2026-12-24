"""Structural checks for the bundled cellular-renewal Shortcut workflow."""

import os
import hashlib
import plistlib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "cellular-renewal.workflow.shortcut")
PACKAGED = os.path.join(ROOT, "baristore", "cellular-renewal.shortcut")
PACKAGED_SHA256 = "2b116f237e83b6b73f87c0c9441154d6d7813f0a6b0cbf96579ecb6345639f4c"


class CellularShortcut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIXTURE, "rb") as f:
            cls.workflow = plistlib.load(f)
        cls.actions = cls.workflow["WFWorkflowActions"]

    def test_packaged_shortcut_has_signed_file_magic(self):
        with open(PACKAGED, "rb") as f:
            self.assertEqual(f.read(4), b"AEA1")
        with open(PACKAGED, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), PACKAGED_SHA256)

    def test_starts_once_then_uses_only_quick_extension_commands(self):
        actions = self.actions
        long_commands = [a for a in actions
                         if a["WFWorkflowActionIdentifier"] == "AsheKube.app.a-Shell.ExecuteLongCommandIntent"]
        self.assertEqual(long_commands, [], "the cellular Shortcut must not acquire the Long Command lock")
        commands = [a for a in actions
                    if a["WFWorkflowActionIdentifier"] == "AsheKube.app.a-Shell.ExecuteCommandIntent"]
        self.assertEqual(len(commands), 2)
        params = [a["WFWorkflowActionParameters"] for a in commands]
        self.assertEqual([p["command"] for p in params], [
            "baristore refresh --shortcut-start", "baristore refresh --shortcut-poll"])
        for p in params:
            self.assertEqual(p["openWindow"], "close")
            self.assertFalse(p["keepGoing"])
            self.assertFalse(p["ShowWhenRun"])
            self.assertEqual(p["AppIntentDescriptor"]["AppIntentIdentifier"], "ExecuteCommandIntent")
        positions = [actions.index(a) for a in commands]
        repeat_begin = next(i for i, a in enumerate(actions)
                            if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.repeat.count"
                            and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 0)
        repeat_end = next(i for i, a in enumerate(actions)
                          if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.repeat.count"
                          and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 2)
        self.assertLess(positions[0], repeat_begin)
        self.assertLess(repeat_begin, positions[1])
        self.assertLess(positions[1], repeat_end)
        self.assertEqual(actions[repeat_begin]["WFWorkflowActionParameters"]["WFRepeatCount"], 70.0)
        self.assertTrue(any(a["WFWorkflowActionIdentifier"] == "is.workflow.actions.delay"
                            and a["WFWorkflowActionParameters"].get("WFDelayTime") == 1.0
                            for a in actions[positions[1] + 1:repeat_end]))

    def test_stage_checks_use_poll_output_and_terminal_branches_exit(self):
        actions = self.actions
        poll = next(a for a in actions if a["WFWorkflowActionIdentifier"] ==
                    "AsheKube.app.a-Shell.ExecuteCommandIntent"
                    and a["WFWorkflowActionParameters"]["command"] == "baristore refresh --shortcut-poll")
        poll_uuid = poll["WFWorkflowActionParameters"]["UUID"]
        starts = [(i, a) for i, a in enumerate(actions)
                  if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                  and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 0]
        ends = [(i, a) for i, a in enumerate(actions)
                if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 2]
        expected = [(99, "AIRPLANE_ON"), (99, "AIRPLANE_OFF"), (99, "VPN_CONNECT"), (99, "NEEDS_APP"),
                    (99, "CHECK_NETWORK"), (99, "CHECK_DEVICE"), (8, "DONE|"), (8, "FAILED|")]
        self.assertEqual([(a["WFWorkflowActionParameters"].get("WFCondition"),
                           a["WFWorkflowActionParameters"].get("WFConditionalActionString"))
                          for _, a in starts], expected)
        self.assertEqual(len(ends), len(starts))
        start_groups = [a["WFWorkflowActionParameters"]["GroupingIdentifier"] for _, a in starts]
        end_groups = [a["WFWorkflowActionParameters"]["GroupingIdentifier"] for _, a in ends]
        self.assertEqual(set(start_groups), set(end_groups))
        self.assertEqual(len(set(start_groups)), len(starts))
        for _, action in starts:
            ref = action["WFWorkflowActionParameters"]["WFInput"]["Variable"]["Value"]
            self.assertEqual(ref["OutputUUID"], poll_uuid)
            self.assertEqual(ref["OutputName"], "Execute Command")

    def test_terminal_and_manual_branches_show_a_message_then_exit(self):
        actions = self.actions
        poll = next(a for a in actions if a["WFWorkflowActionIdentifier"] ==
                    "AsheKube.app.a-Shell.ExecuteCommandIntent"
                    and a["WFWorkflowActionParameters"]["command"] == "baristore refresh --shortcut-poll")
        poll_uuid = poll["WFWorkflowActionParameters"]["UUID"]
        starts = [(i, a) for i, a in enumerate(actions)
                  if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                  and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 0]
        expected = {"NEEDS_APP", "CHECK_NETWORK", "CHECK_DEVICE", "DONE|", "FAILED|"}
        self.assertEqual({a["WFWorkflowActionParameters"]["WFConditionalActionString"]
                          for _, a in starts} & expected, expected)
        for i, start in starts:
            status = start["WFWorkflowActionParameters"]["WFConditionalActionString"]
            if status not in expected:
                continue
            group = start["WFWorkflowActionParameters"]["GroupingIdentifier"]
            end = next(j for j in range(i + 1, len(actions))
                       if actions[j]["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                       and actions[j]["WFWorkflowActionParameters"].get("WFControlFlowMode") == 2
                       and actions[j]["WFWorkflowActionParameters"].get("GroupingIdentifier") == group)
            body = actions[i + 1:end]
            self.assertEqual(body[-1]["WFWorkflowActionIdentifier"], "is.workflow.actions.exit", status)
            self.assertEqual(body[0]["WFWorkflowActionIdentifier"], "is.workflow.actions.showresult", status)
            text = body[0]["WFWorkflowActionParameters"]["Text"]
            if status in ("DONE|", "FAILED|"):
                self.assertEqual(text["WFSerializationType"], "WFTextTokenString")
                self.assertEqual(text["Value"]["string"], "\ufffc")
                attachment = text["Value"]["attachmentsByRange"]["{0, 1}"]
                self.assertEqual(attachment["Type"], "ActionOutput")
                self.assertEqual(attachment["OutputUUID"], poll_uuid)
                self.assertEqual(attachment["OutputName"], "Execute Command")
            else:
                self.assertIn(status, text)

    def test_original_shadowrocket_and_airplane_actions_are_preserved_once(self):
        identifiers = [a["WFWorkflowActionIdentifier"] for a in self.actions]
        self.assertEqual(identifiers.count("com.liguangming.Shadowrocket.DLWStartTunnelIntent"), 1)
        self.assertEqual(identifiers.count("is.workflow.actions.airplanemode.set"), 2)

    def test_shadowrocket_is_only_in_vpn_branch_and_terminal_branches_stop(self):
        shadowrocket = "com.liguangming.Shadowrocket.DLWStartTunnelIntent"
        localdev = "com.jkcoxson.LocalDevVPN.ControlLocalDevVPNIntent"
        identifiers = [a["WFWorkflowActionIdentifier"] for a in self.actions]
        self.assertNotIn(localdev, identifiers)

        branches = {}
        for i, action in enumerate(self.actions):
            p = action["WFWorkflowActionParameters"]
            if (action["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                    and p.get("WFControlFlowMode") == 0):
                group = p["GroupingIdentifier"]
                end = next(j for j in range(i + 1, len(self.actions))
                           if self.actions[j]["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                           and self.actions[j]["WFWorkflowActionParameters"].get("WFControlFlowMode") == 2
                           and self.actions[j]["WFWorkflowActionParameters"].get("GroupingIdentifier") == group)
                branches[p["WFConditionalActionString"]] = self.actions[i + 1:end]

        self.assertEqual([a["WFWorkflowActionIdentifier"] for a in branches["VPN_CONNECT"]], [shadowrocket])
        for status in ("DONE|", "FAILED|"):
            self.assertEqual([a["WFWorkflowActionIdentifier"] for a in branches[status]],
                             ["is.workflow.actions.showresult", "is.workflow.actions.exit"])


if __name__ == "__main__":
    unittest.main()
