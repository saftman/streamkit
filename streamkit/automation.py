"""Pure automation rule engine for streamkit.

This module evaluates declarative automation rules against explicit runtime state
and events. It is intentionally backend-agnostic: callers provide state/events and
execute returned actions through their own integrations (OBS, notifications, etc.).

No shell/command execution actions are supported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence


SUPPORTED_TRIGGERS = {
    "bitrate_below",
    "bitrate_recovered",
    "encoder_disconnected",
    "encoder_reconnected",
    "obs_scene_changed",
    "stream_started",
    "stream_stopped",
    "server_overloaded",
    "scheduled_time",
    "manual",
}

SUPPORTED_ACTION_TYPES = {
    "switch_obs_scene",
    "set_obs_source_enabled",
    "set_audio_muted",
    "activate_brb",
    "send_notification",
    "create_stream_marker",
    "record_incident",
    "run_automation",
}

# Actions that mutate the same OBS scene/BRB target should not be emitted together.
_CONFLICT_KEYS = {
    "switch_obs_scene": "obs.scene",
    "activate_brb": "obs.scene",
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


@dataclass(frozen=True)
class AutomationAction:
    type: str
    params: Mapping[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.type not in SUPPORTED_ACTION_TYPES:
            raise ValueError(f"unsupported action type: {self.type!r}")
        if not isinstance(self.params, Mapping):
            raise ValueError("action params must be a mapping")
        # Explicitly block command execution primitives.
        for forbidden in ("command", "shell", "argv", "exec"):
            if forbidden in self.params:
                raise ValueError(f"action param {forbidden!r} is not allowed")


@dataclass(frozen=True)
class AutomationRule:
    name: str
    trigger: str
    actions: Sequence[AutomationAction]
    conditions: Mapping[str, Any] = field(default_factory=dict)
    enabled: bool = True
    priority: int = 100
    delay_seconds: float = 0.0
    cooldown_seconds: float = 0.0
    hysteresis_seconds: float = 0.0

    def validate(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("rule name must be a non-empty string")
        if self.trigger not in SUPPORTED_TRIGGERS:
            raise ValueError(f"unsupported trigger: {self.trigger!r}")
        if not isinstance(self.conditions, Mapping):
            raise ValueError("conditions must be a mapping")
        if not self.actions:
            raise ValueError("rule must define at least one action")
        for action in self.actions:
            action.validate()
        for field_name in ("priority",):
            if not isinstance(getattr(self, field_name), int):
                raise ValueError(f"{field_name} must be an int")
        for field_name in ("delay_seconds", "cooldown_seconds", "hysteresis_seconds"):
            value = getattr(self, field_name)
            if not _is_number(value) or value < 0:
                raise ValueError(f"{field_name} must be a non-negative number")


@dataclass(frozen=True)
class AutomationEvent:
    type: str
    timestamp: float
    data: Mapping[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        if self.type not in SUPPORTED_TRIGGERS:
            raise ValueError(f"unsupported event type: {self.type!r}")
        if not _is_number(self.timestamp) or self.timestamp < 0:
            raise ValueError("event timestamp must be a non-negative number")
        if not isinstance(self.data, Mapping):
            raise ValueError("event data must be a mapping")


@dataclass
class PlannedAction:
    rule_name: str
    action: AutomationAction
    execute_at: float
    event_type: str


@dataclass
class EngineState:
    last_executed_at: Dict[str, float] = field(default_factory=dict)
    last_trigger_at: Dict[str, float] = field(default_factory=dict)
    history: List[Dict[str, Any]] = field(default_factory=list)


class AutomationEngine:
    """Evaluate rules against events using explicit state.

    State keys used by conditions (all optional):
    - current_scene: str
    - active_source: str
    - connection_duration_seconds: number
    - automation_enabled: bool
    - manual_override_active: bool
    - now: number (defaults to event.timestamp)
    """

    def __init__(self, rules: Sequence[AutomationRule], *, max_history: int = 200):
        self.rules = list(rules)
        for rule in self.rules:
            rule.validate()
        self.max_history = max_history
        self.state = EngineState()

    def _record_history(self, entry: Dict[str, Any]) -> None:
        self.state.history.append(entry)
        if len(self.state.history) > self.max_history:
            del self.state.history[: len(self.state.history) - self.max_history]

    def _conditions_match(self, rule: AutomationRule, event: AutomationEvent, runtime_state: Mapping[str, Any]) -> bool:
        conditions = rule.conditions
        for key, expected in conditions.items():
            if key == "min_connection_duration_seconds":
                actual = runtime_state.get("connection_duration_seconds")
                if not _is_number(actual) or float(actual) < float(expected):
                    return False
                continue
            if key == "max_connection_duration_seconds":
                actual = runtime_state.get("connection_duration_seconds")
                if not _is_number(actual) or float(actual) > float(expected):
                    return False
                continue
            if key == "min_seconds_since_last_action":
                last = self.state.last_executed_at.get(rule.name)
                now = float(runtime_state.get("now", event.timestamp))
                if last is not None and (now - last) < float(expected):
                    return False
                continue
            # Exact-match condition (scene/source/flags).
            if runtime_state.get(key) != expected:
                return False
        return True

    def _hysteresis_allows(self, rule: AutomationRule, event: AutomationEvent) -> bool:
        if rule.hysteresis_seconds <= 0:
            return True
        last = self.state.last_trigger_at.get(rule.name)
        if last is None:
            return True
        return (event.timestamp - last) >= rule.hysteresis_seconds

    def _cooldown_allows(self, rule: AutomationRule, event: AutomationEvent) -> bool:
        if rule.cooldown_seconds <= 0:
            return True
        last = self.state.last_executed_at.get(rule.name)
        if last is None:
            return True
        return (event.timestamp - last) >= rule.cooldown_seconds

    def evaluate(
        self,
        event: AutomationEvent,
        runtime_state: Optional[Mapping[str, Any]] = None,
        *,
        dry_run: bool = False,
    ) -> List[PlannedAction]:
        """Evaluate an event and return planned actions.

        In dry-run mode, no cooldown/history/execution timestamps are committed.
        """
        event.validate()
        state = dict(runtime_state or {})
        state.setdefault("now", event.timestamp)
        state.setdefault("automation_enabled", True)
        state.setdefault("manual_override_active", False)

        if not state.get("automation_enabled", True):
            return []

        candidates: List[AutomationRule] = []
        for rule in sorted(self.rules, key=lambda r: (r.priority, r.name)):
            if not rule.enabled:
                continue
            if rule.trigger != event.type:
                continue
            if not self._hysteresis_allows(rule, event):
                continue
            if not self._cooldown_allows(rule, event):
                continue
            if not self._conditions_match(rule, event, state):
                continue
            candidates.append(rule)

        # Conflict prevention: keep highest-priority rule per target.
        selected: List[AutomationRule] = []
        used_targets: set[str] = set()
        for rule in candidates:
            targets = {_CONFLICT_KEYS.get(a.type, f"action:{a.type}:{id(a)}") for a in rule.actions}
            conflict_targets = {t for t in targets if t in used_targets and not t.startswith("action:")}
            if conflict_targets:
                continue
            selected.append(rule)
            used_targets.update(t for t in targets if not t.startswith("action:"))

        # Loop prevention: do not allow a rule to trigger another run_automation of itself.
        planned: List[PlannedAction] = []
        for rule in selected:
            for action in rule.actions:
                if action.type == "run_automation":
                    target = action.params.get("name")
                    if target == rule.name:
                        raise ValueError(f"rule {rule.name!r} cannot trigger itself")
                planned.append(
                    PlannedAction(
                        rule_name=rule.name,
                        action=action,
                        execute_at=event.timestamp + float(rule.delay_seconds),
                        event_type=event.type,
                    )
                )

        if not dry_run:
            for rule in selected:
                self.state.last_trigger_at[rule.name] = event.timestamp
                self.state.last_executed_at[rule.name] = event.timestamp
                self._record_history(
                    {
                        "rule": rule.name,
                        "trigger": event.type,
                        "timestamp": event.timestamp,
                        "execute_at": event.timestamp + float(rule.delay_seconds),
                        "actions": [a.type for a in rule.actions],
                        "dry_run": False,
                    }
                )

        return planned
