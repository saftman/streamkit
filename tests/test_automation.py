import unittest

from streamkit.automation import (
    AutomationAction,
    AutomationEngine,
    AutomationEvent,
    AutomationRule,
)


class TestAutomationEngine(unittest.TestCase):
    def test_bitrate_below_triggers_action(self) -> None:
        rule = AutomationRule(
            name="brb-on-low-bitrate",
            trigger="bitrate_below",
            conditions={"automation_enabled": True, "manual_override_active": False},
            actions=[AutomationAction("activate_brb", {"scene": "BRB"})],
            cooldown_seconds=30,
        )
        engine = AutomationEngine([rule])
        actions = engine.evaluate(
            AutomationEvent("bitrate_below", 100.0, {"bitrate_kbps": 900}),
            {"automation_enabled": True, "manual_override_active": False},
        )
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0].rule_name, "brb-on-low-bitrate")
        self.assertEqual(actions[0].action.type, "activate_brb")
        self.assertEqual(actions[0].execute_at, 100.0)

    def test_cooldown_blocks_repeat(self) -> None:
        rule = AutomationRule(
            name="notify",
            trigger="encoder_disconnected",
            actions=[AutomationAction("send_notification", {"channel": "local"})],
            cooldown_seconds=60,
        )
        engine = AutomationEngine([rule])
        first = engine.evaluate(AutomationEvent("encoder_disconnected", 10.0), {})
        second = engine.evaluate(AutomationEvent("encoder_disconnected", 30.0), {})
        third = engine.evaluate(AutomationEvent("encoder_disconnected", 71.0), {})
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 0)
        self.assertEqual(len(third), 1)

    def test_hysteresis_blocks_rapid_retrigger(self) -> None:
        rule = AutomationRule(
            name="recover",
            trigger="bitrate_recovered",
            actions=[AutomationAction("switch_obs_scene", {"scene": "Live"})],
            hysteresis_seconds=10,
        )
        engine = AutomationEngine([rule])
        self.assertEqual(len(engine.evaluate(AutomationEvent("bitrate_recovered", 0.0), {})), 1)
        self.assertEqual(len(engine.evaluate(AutomationEvent("bitrate_recovered", 5.0), {})), 0)
        self.assertEqual(len(engine.evaluate(AutomationEvent("bitrate_recovered", 11.0), {})), 1)

    def test_priority_and_conflict_prevention(self) -> None:
        low = AutomationRule(
            name="low-priority-scene",
            trigger="manual",
            priority=200,
            actions=[AutomationAction("switch_obs_scene", {"scene": "Live"})],
        )
        high = AutomationRule(
            name="high-priority-brb",
            trigger="manual",
            priority=10,
            actions=[AutomationAction("activate_brb", {"scene": "BRB"})],
        )
        engine = AutomationEngine([low, high])
        actions = engine.evaluate(AutomationEvent("manual", 1.0), {})
        self.assertEqual([a.rule_name for a in actions], ["high-priority-brb"])

    def test_manual_override_condition(self) -> None:
        rule = AutomationRule(
            name="auto-switch",
            trigger="bitrate_recovered",
            conditions={"manual_override_active": False},
            actions=[AutomationAction("switch_obs_scene", {"scene": "Live"})],
        )
        engine = AutomationEngine([rule])
        blocked = engine.evaluate(
            AutomationEvent("bitrate_recovered", 1.0),
            {"manual_override_active": True},
        )
        allowed = engine.evaluate(
            AutomationEvent("bitrate_recovered", 2.0),
            {"manual_override_active": False},
        )
        self.assertEqual(blocked, [])
        self.assertEqual(len(allowed), 1)

    def test_dry_run_does_not_commit_cooldown(self) -> None:
        rule = AutomationRule(
            name="notify",
            trigger="server_overloaded",
            actions=[AutomationAction("record_incident", {"kind": "overload"})],
            cooldown_seconds=60,
        )
        engine = AutomationEngine([rule])
        dry = engine.evaluate(AutomationEvent("server_overloaded", 1.0), {}, dry_run=True)
        real = engine.evaluate(AutomationEvent("server_overloaded", 2.0), {}, dry_run=False)
        after = engine.evaluate(AutomationEvent("server_overloaded", 3.0), {}, dry_run=False)
        self.assertEqual(len(dry), 1)
        self.assertEqual(len(real), 1)
        self.assertEqual(len(after), 0)  # cooldown committed only by real run

    def test_delay_schedules_execution(self) -> None:
        rule = AutomationRule(
            name="delayed-brb",
            trigger="encoder_disconnected",
            delay_seconds=5,
            actions=[AutomationAction("activate_brb", {})],
        )
        engine = AutomationEngine([rule])
        actions = engine.evaluate(AutomationEvent("encoder_disconnected", 100.0), {})
        self.assertEqual(actions[0].execute_at, 105.0)

    def test_rejects_shell_execution_params(self) -> None:
        rule = AutomationRule(
            name="bad",
            trigger="manual",
            actions=[AutomationAction("send_notification", {"command": "rm -rf /"})],
        )
        with self.assertRaises(ValueError):
            AutomationEngine([rule])

    def test_rejects_self_trigger_loop(self) -> None:
        rule = AutomationRule(
            name="loop",
            trigger="manual",
            actions=[AutomationAction("run_automation", {"name": "loop"})],
        )
        engine = AutomationEngine([rule])
        with self.assertRaises(ValueError):
            engine.evaluate(AutomationEvent("manual", 1.0), {})

    def test_unknown_trigger_rejected(self) -> None:
        rule = AutomationRule(
            name="bad",
            trigger="bitrate_below",
            actions=[AutomationAction("activate_brb", {})],
        )
        engine = AutomationEngine([rule])
        with self.assertRaises(ValueError):
            engine.evaluate(AutomationEvent("not_a_real_event", 1.0), {})


if __name__ == "__main__":
    unittest.main()
