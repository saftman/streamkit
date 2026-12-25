import unittest

from streamkit.obs import brb_scene_collection


class BrbSceneCollectionTests(unittest.TestCase):
    def test_scene_items_are_stored_in_settings_items(self):
        col = brb_scene_collection(text="BRB", image_path="C:/overlay.png")
        live, brb = col["sources"][0], col["sources"][1]
        self.assertEqual(live["settings"]["items"], [])
        self.assertNotIn("items", brb)
        items = brb["settings"]["items"]
        self.assertEqual([i["sourceName"] for i in items], ["BRB Text", "BRB Image"])
        self.assertEqual([i["id"] for i in items], [1, 2])
        self.assertEqual(brb["settings"]["id_counter"], 3)
        for item in items:
            self.assertTrue(item["visible"])
            self.assertEqual(item["pos"], {"x": 0.0, "y": 0.0})
            self.assertEqual(item["scale"], {"x": 1.0, "y": 1.0})
            self.assertEqual(item["rot"], 0.0)

    def test_image_only_collection(self):
        col = brb_scene_collection(text="", image_path="C:/overlay.png")
        brb = col["sources"][1]
        items = brb["settings"]["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["sourceName"], "BRB Image")
        self.assertEqual(items[0]["id"], 1)
        self.assertEqual([s["name"] for s in col["sources"]], ["Live", "BRB", "BRB Image"])

    def test_custom_text_source_id_for_macos_and_linux(self):
        col = brb_scene_collection(text="BRB", text_source_id="text_ft2_source_v2")
        text_source = [s for s in col["sources"] if s["name"] == "BRB Text"][0]
        self.assertEqual(text_source["id"], "text_ft2_source_v2")


if __name__ == "__main__":
    unittest.main()
