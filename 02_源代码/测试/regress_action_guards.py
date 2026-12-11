"""离线回归：握拳误触、回位误翻，以及正常动作的再次触发。"""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "核心"))
import hand_frame_ocr as engine  # noqa: E402


RELEASED = (1.4, 1.4, 1.4, 1.4)
FIST = (0.75, 0.75, 0.75, 0.75)
AMBIGUOUS = (1.04, 1.00, 1.01, 0.98)


class FistGuardTests(unittest.TestCase):
    def setUp(self):
        self.tracker = engine.FistTracker()
        self.now = 0.0
        self.actions = []
        ratios = patch.object(engine, "hand_ratios", side_effect=lambda hand: (hand, 0.12))
        ratios.start()
        self.addCleanup(ratios.stop)

    def feed(self, pose, seconds, *, fps=30, allow_exit=True, panel_open=False, send_ok=True):
        for _ in range(max(1, round(seconds * fps))):
            self.now += 1 / fps
            action = self.tracker.update(pose, self.now, panel_open=panel_open, allow_exit=allow_exit)
            if action:
                self.actions.append(action)
                if action == "exit" and send_ok:
                    self.tracker.note_exit(self.now)

    def test_already_held_fist_requires_observed_open_palm(self):
        self.feed(FIST, 0.6)
        self.assertEqual(self.actions, [])
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit"])

    def test_short_fist_does_not_exit_even_at_high_fps(self):
        self.feed(RELEASED, 0.2, fps=120)
        self.feed(FIST, 0.1, fps=120)
        self.feed(RELEASED, 0.2, fps=120)
        self.assertEqual(self.actions, [])

    def test_held_fist_does_not_repeat_after_missed_frame_or_ambiguous_pose(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.feed(AMBIGUOUS, 0.17)
        self.feed(FIST, 0.4)
        self.feed(None, 0.03)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit"])

    def test_deliberate_double_fist_can_show_desktop(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit", "desktop"])

    def test_brief_false_release_cannot_start_second_fist(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.feed(RELEASED, 0.06)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit"])

    def test_uncertain_hand_or_intervening_action_cancels_double_fist(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.feed(RELEASED, 0.2, allow_exit=False)
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit", "exit"])

    def test_camera_pause_cannot_complete_fist_confirmation(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.1)
        self.now += 0.4
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, [])

    def test_failed_exit_does_not_count_toward_desktop_action(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4, send_ok=False)
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit", "exit"])

    def test_expired_first_fist_does_not_count_toward_desktop_action(self):
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 2.6)
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["exit", "exit"])

    def test_closing_panel_does_not_send_or_prime_system_action(self):
        self.feed(RELEASED, 0.2, panel_open=True, allow_exit=False)
        self.feed(FIST, 0.4, panel_open=True, allow_exit=False)
        self.feed(FIST, 0.4, allow_exit=False)
        self.feed(FIST, 0.4)
        self.feed(RELEASED, 0.2)
        self.feed(FIST, 0.4)
        self.assertEqual(self.actions, ["close", "exit"])


class SwipeGuardTests(unittest.TestCase):
    def run_swipe(self, positions, *, fast=False):
        ratios = (1.55, 1.6, 0.8, 0.78) if fast else RELEASED
        tracker = engine.SlideTracker()
        actions = []
        with (patch.object(engine, "hand_ratios", return_value=(ratios, 0.12)),
              patch.object(engine, "SWIPE_LEFT_IS_NEXT", True)):
            for frame, x in enumerate(positions):
                hand = [SimpleNamespace(x=x, y=0.5)] * 21
                action = tracker.update(hand, frame / 30, fast=fast)
                if action:
                    actions.append(action)
        return actions

    def test_single_landmark_jump_does_not_turn_page(self):
        self.assertEqual(self.run_swipe([0.5] * 16 + [0.64] + [0.5] * 16), [])

    def test_one_frame_return_cannot_rearm_same_swipe(self):
        positions = [0.75 - i * 0.02 for i in range(19)]
        peak = positions[-1]
        jump = peak + 0.11
        positions += [jump] + [jump - i * 0.02 for i in range(1, 13)]
        self.assertEqual(self.run_swipe(positions), ["next"])

    def test_small_return_at_end_of_two_finger_swipe_does_not_flip_back(self):
        positions = [0.75 - i * 0.02 for i in range(19)]
        peak = positions[-1]
        positions += [peak] * 4 + [peak + i * 0.075 / 4 for i in range(1, 5)]
        positions += [peak + 0.075 - i * 0.02 for i in range(1, 13)]
        self.assertEqual(self.run_swipe(positions, fast=True), ["next"])


if __name__ == "__main__":
    unittest.main()
