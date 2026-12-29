"""Example StreamKit plugin: registers read-only tool metadata only."""


def register(api):
    api.register_tool(
        "hello",
        "Hello plugin",
        "Example read-only tool registered by the sample StreamKit plugin.",
    )
