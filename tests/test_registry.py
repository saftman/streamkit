import unittest

from streamkit import registry
from streamkit.registry import (
    ToolInfo,
    clear_registry,
    get_tool,
    list_tools,
    list_tools_by_category,
    register_tool,
    unregister_tool,
)


class TestToolRegistry(unittest.TestCase):
    def setUp(self) -> None:
        clear_registry()

    def tearDown(self) -> None:
        clear_registry()

    def test_register_and_get_tool(self) -> None:
        info = register_tool(
            "parse",
            "streamkit.ingest.parse_ingest",
            category="ingest",
            description="Parse ingest URLs",
        )
        self.assertIsInstance(info, ToolInfo)
        self.assertEqual(info.name, "parse")
        self.assertEqual(info.module, "streamkit.ingest.parse_ingest")
        self.assertEqual(info.category, "ingest")
        self.assertEqual(info.description, "Parse ingest URLs")

        fetched = get_tool("parse")
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.name, "parse")

    def test_duplicate_registration_raises(self) -> None:
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        with self.assertRaises(ValueError):
            register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")

    def test_duplicate_registration_can_overwrite_when_requested(self) -> None:
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        updated = register_tool(
            "parse",
            "streamkit.ingest.parse_ingest_v2",
            category="ingest",
            description="updated",
            overwrite=True,
        )
        self.assertEqual(updated.module, "streamkit.ingest.parse_ingest_v2")
        self.assertEqual(get_tool("parse").description, "updated")  # type: ignore[union-attr]

    def test_list_tools_returns_copy(self) -> None:
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        tools = list_tools()
        tools["fake"] = ToolInfo(name="fake", module="x")  # type: ignore[assignment]
        self.assertNotIn("fake", list_tools())
        self.assertIn("parse", list_tools())

    def test_list_tools_by_category(self) -> None:
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        register_tool("mask", "streamkit.ingest.mask_ingest", category="ingest")
        register_tool("brb", "streamkit.obs.brb_scene_collection", category="obs")

        ingest_tools = list_tools_by_category("ingest")
        self.assertEqual(set(ingest_tools.keys()), {"parse", "mask"})
        self.assertEqual(set(list_tools_by_category("obs").keys()), {"brb"})
        self.assertEqual(list_tools_by_category("missing"), {})

    def test_unregister_tool(self) -> None:
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        self.assertTrue(unregister_tool("parse"))
        self.assertIsNone(get_tool("parse"))
        self.assertFalse(unregister_tool("parse"))

    def test_validation(self) -> None:
        with self.assertRaises(ValueError):
            register_tool("", "streamkit.ingest.parse_ingest")
        with self.assertRaises(ValueError):
            register_tool("parse", "")
        with self.assertRaises(ValueError):
            register_tool("parse", "streamkit.ingest.parse_ingest", category="")

    def test_registry_module_exports_mappingproxy(self) -> None:
        # TOOL_REGISTRY should be a live read-only view
        register_tool("parse", "streamkit.ingest.parse_ingest", category="ingest")
        self.assertIn("parse", registry.TOOL_REGISTRY)
        with self.assertRaises(TypeError):
            registry.TOOL_REGISTRY["x"] = ToolInfo(name="x", module="m")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
