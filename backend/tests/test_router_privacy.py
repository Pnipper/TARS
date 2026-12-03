import asyncio

from tars.brain.providers import ProviderError
from tars.brain.router import BrainRouter
from tars.config import Settings


class FakeProvider:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []

    async def stream(self, messages, temperature=0.7, max_tokens=None):
        self.calls.append(messages)
        if self.fail:
            raise ProviderError("down")
        for tok in (f"{self.name} ", "reply."):
            yield tok

    async def aclose(self):
        pass


def run(router, prompt, override=None):
    async def go():
        return [e async for e in router.stream(prompt, override)]
    return asyncio.run(go())


def make(mode="AUTO", online=True, cloud_fail=False):
    s = Settings(mode=mode)
    cloud, local = FakeProvider("cloud", cloud_fail), FakeProvider("local")
    state = {"online": online}
    r = BrainRouter(cloud, local, settings=lambda: s, is_online=lambda: state["online"])
    return r, s, cloud, local, state


def all_text(calls):
    return " ".join(m["content"] for msgs in calls for m in msgs)


def test_local_turns_never_reach_cloud():
    r, s, cloud, local, _ = make("LOCAL")
    run(r, "my secret is 4242")
    s.mode = "ONLINE"
    run(r, "what did I just tell you?")
    assert "4242" not in all_text(cloud.calls)
    assert "4242" in all_text(local.calls)
    run(r, "ask local", override="local")   # local still sees everything
    assert "4242" in all_text(local.calls[-1:])


def test_ask_offline_override_is_private():
    r, s, cloud, local, _ = make("ONLINE")
    run(r, "hidden thing", override="local")
    run(r, "next")
    assert "hidden thing" not in all_text(cloud.calls)


def test_failover_when_cloud_errors():
    r, *_ = make("ONLINE", cloud_fail=True)
    ev = run(r, "hi")
    kinds = [e.kind for e in ev]
    assert "notice" in kinds and ev[-1].kind == "done" and ev[-1].brain == "local"
    assert ev[-1].private is False   # failover is not a privacy lock


def test_offline_goes_local_without_trying_cloud():
    r, s, cloud, local, _ = make("AUTO", online=False)
    run(r, "hi")
    assert not cloud.calls and local.calls
