from tars.brain.commands import parse


def test_mode_switches():
    assert parse("Hey TARS, go local").args == {"mode": "LOCAL"}
    assert parse("switch to offline brain").args == {"mode": "LOCAL"}
    assert parse("use cloud brain.").args == {"mode": "ONLINE"}
    assert parse("auto mode").args == {"mode": "AUTO"}


def test_override_keeps_prompt():
    c = parse("Ask offline: what is my blood type?")
    assert c.kind == "override" and c.args == {"brain": "local"}
    assert c.remainder == "what is my blood type?"


def test_misc():
    assert parse("Stop").kind == "stop"
    assert parse("go quiet").kind == "mute"
    assert parse("switch to offline voice").kind == "voice_offline"
    assert parse("set humor to 60%").args == {"dial": "humor", "value": 60}
    assert parse("Honesty 95 percent").args == {"dial": "honesty", "value": 95}
    assert parse("what is the local weather").kind == "none"
