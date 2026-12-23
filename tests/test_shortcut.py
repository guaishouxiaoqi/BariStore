"""Structural checks for the bundled cellular-renewal Shortcut workflow."""

import os
import plistlib
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "cellular-renewal.workflow.shortcut")


class CellularShortcut(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIXTURE, "rb") as f:
            cls.workflow = plistlib.load(f)
        cls.actions = cls.workflow["WFWorkflowActions"]

    def test_each_iteration_runs_refresh_once_and_routes_its_output(self):
        actions = self.actions
        commands = [a for a in actions
                    if a["WFWorkflowActionIdentifier"] == "AsheKube.app.a-Shell.ExecuteLongCommandIntent"]
        self.assertEqual([a["WFWorkflowActionParameters"].get("command") for a in commands],
                         ["baristore refresh --shortcut"])
        command_uuid = commands[0]["WFWorkflowActionParameters"]["UUID"]

        repeat = [a for a in actions if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.repeat.count"]
        self.assertEqual(len(repeat), 2)
        self.assertEqual(repeat[0]["WFWorkflowActionParameters"]["WFRepeatCount"], 70.0)
        self.assertEqual(repeat[0]["WFWorkflowActionParameters"]["WFControlFlowMode"], 0)
        self.assertEqual(repeat[1]["WFWorkflowActionParameters"]["WFControlFlowMode"], 2)
        self.assertEqual(repeat[0]["WFWorkflowActionParameters"]["GroupingIdentifier"],
                         repeat[1]["WFWorkflowActionParameters"]["GroupingIdentifier"])

        starts = [a for a in actions if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                  and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 0]
        ends = [a for a in actions if a["WFWorkflowActionIdentifier"] == "is.workflow.actions.conditional"
                and a["WFWorkflowActionParameters"].get("WFControlFlowMode") == 2]
        expected = [(4, "AIRPLANE_ON"), (4, "AIRPLANE_OFF"), (4, "VPN_CONNECT"), (4, "NEEDS_APP"),
                    (4, "CHECK_NETWORK"), (4, "CHECK_DEVICE"), (8, "DONE|"), (8, "FAILED|")]
        self.assertEqual([(a["WFWorkflowActionParameters"].get("WFCondition"),
                           a["WFWorkflowActionParameters"].get("WFConditionalActionString")) for a in starts],
                         expected)
        self.assertEqual(len(ends), len(starts))
        start_groups = [a["WFWorkflowActionParameters"]["GroupingIdentifier"] for a in starts]
        end_groups = [a["WFWorkflowActionParameters"]["GroupingIdentifier"] for a in ends]
        self.assertEqual(set(start_groups), set(end_groups))
        self.assertEqual(len(set(start_groups)), len(starts))
        for a in starts:
            ref = a["WFWorkflowActionParameters"]["WFInput"]["Variable"]["Value"]
            self.assertEqual(ref["OutputUUID"], command_uuid)
            self.assertEqual(ref["OutputName"], "Execute Long Command")

    def test_terminal_and_manual_branches_show_a_message_then_exit(self):
        actions = self.actions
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
            else:
                self.assertIn(status, text)

    def test_original_shadowrocket_and_airplane_actions_are_kept_only_for_stages(self):
        identifiers = [a["WFWorkflowActionIdentifier"] for a in self.actions]
        self.assertEqual(identifiers.count("com.liguangming.Shadowrocket.DLWStartTunnelIntent"), 1)
        self.assertEqual(identifiers.count("is.workflow.actions.airplanemode.set"), 2)


if __name__ == "__main__":
    unittest.main()
