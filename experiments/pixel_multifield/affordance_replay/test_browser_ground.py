import unittest
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright=None

from browser_ground import FIXTURE_HTML, capture_affordances
from contracts import admit_action


@unittest.skipIf(sync_playwright is None,"Playwright is not installed")
class BrowserAffordanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright=sync_playwright().start()
        try:
            cls.browser=cls.playwright.chromium.launch(headless=True)
        except Exception:
            cls.playwright.stop()
            raise

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.context=self.browser.new_context(
            viewport={"width":360,"height":180},device_scale_factor=1,
            color_scheme="light",locale="en-US",timezone_id="UTC",
            reduced_motion="reduce")
        self.context.set_offline(True)
        self.page=self.context.new_page()
        self.page.set_content(FIXTURE_HTML,wait_until="domcontentloaded")

    def tearDown(self):
        self.context.close()

    def capture(self,revision=0):
        return capture_affordances(
            self.page,source_id="pixel-offline-browser-fixture",
            ground_version="pixel-affordance-ground-v1",
            source_revision=revision,intention_id="navigate-visible-workspace",
            intention_revision=1)

    def test_visible_accessible_controls_and_unknown_preconditions(self):
        ground=self.capture()
        indexed={item.control_id:item for item in ground.candidates}
        self.assertEqual(set(indexed),{"advance","locked","custom"})
        self.assertEqual(indexed["advance"].accessible_name,"Advance workspace")
        self.assertTrue(indexed["advance"].enabled)
        self.assertFalse(indexed["locked"].enabled)
        self.assertIsNone(indexed["custom"].enabled)
        self.assertEqual(admit_action(indexed["advance"],ground.stamp).status,"ready")
        self.assertEqual(admit_action(indexed["locked"],ground.stamp).status,"disabled")
        self.assertEqual(admit_action(indexed["custom"],ground.stamp).status,"unknown_precondition")

    def test_private_source_revision_can_change_without_visual_change(self):
        before=self.capture(revision=0)
        self.page.evaluate("window.bumpSourceRevision()")
        after=self.capture(revision=1)
        self.assertEqual(before.stamp.frame_digest,after.stamp.frame_digest)
        self.assertEqual(before.png,after.png)
        self.assertEqual(before.dom,after.dom)
        old=next(x for x in before.candidates if x.control_id=="advance")
        self.assertEqual(admit_action(old,after.stamp).status,"stale_source_revision")


if __name__=="__main__":
    unittest.main()
