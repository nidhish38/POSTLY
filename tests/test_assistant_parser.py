from __future__ import annotations

import unittest

from postly.assistant.parser import interpret_command
from postly.library.models import VideoRecord


def video(name: str, path: str, modified: float) -> VideoRecord:
    return VideoRecord(
        path=path, name=name, size_bytes=1024, duration_seconds=10,
        width=1280, height=720, format_name="MP4", modified_at=modified,
    )


class AssistantParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.gta = video("GTA.mp4", r"C:\videos\GTA.mp4", 10)
        self.travel = video("Travel.mp4", r"C:\videos\Travel.mp4", 20)
        self.funny = video("Funny.mp4", r"C:\videos\Funny.mp4", 30)
        self.videos = [self.gta, self.travel, self.funny]

    def test_matches_two_named_videos_to_their_individual_platforms(self) -> None:
        plan = interpret_command(
            "Upload GTA.mp4 to YouTube and Travel.mp4 to Instagram.", self.videos
        )
        self.assertTrue(plan.ready_for_review, plan.questions)
        self.assertEqual(
            [(task.video.name, task.platform) for task in plan.tasks],
            [("GTA.mp4", "YouTube"), ("Travel.mp4", "Instagram")],
        )

    def test_both_platforms_and_quoted_metadata_are_extracted(self) -> None:
        plan = interpret_command(
            'Upload GTA to both platforms as Unlisted title "My title" '
            'description "A description" caption "Weekend" tags "action, gaming" #travel',
            self.videos,
        )
        self.assertTrue(plan.ready_for_review, plan.questions)
        youtube, instagram = plan.tasks
        self.assertEqual(youtube.platform, "YouTube")
        self.assertEqual(youtube.visibility, "Unlisted")
        self.assertEqual(youtube.title, "My title")
        self.assertEqual(youtube.description, "A description")
        self.assertEqual(youtube.tags, ["action", "gaming"])
        self.assertEqual(instagram.platform, "Instagram")
        self.assertTrue(instagram.reels)
        self.assertEqual(instagram.caption, "Weekend")
        self.assertEqual(instagram.hashtags, ["travel"])

    def test_missing_platform_requests_clarification(self) -> None:
        plan = interpret_command("Upload GTA.mp4", self.videos)
        self.assertFalse(plan.ready_for_review)
        self.assertTrue(any("Which platform" in item for item in plan.questions))
        self.assertEqual(plan.tasks, [])

    def test_duplicate_filename_is_ambiguous(self) -> None:
        duplicate = video("GTA.mp4", r"D:\archive\GTA.mp4", 5)
        plan = interpret_command("Upload GTA.mp4 to YouTube", self.videos + [duplicate])
        self.assertFalse(plan.ready_for_review)
        self.assertEqual(plan.tasks, [])
        self.assertTrue(any("more than one file" in item for item in plan.questions))

    def test_latest_and_selected_folder_commands_use_explicit_scope(self) -> None:
        latest = interpret_command("Upload latest two videos to Instagram Reels", self.videos)
        self.assertTrue(latest.ready_for_review, latest.questions)
        self.assertEqual([task.video.name for task in latest.tasks], ["Funny.mp4", "Travel.mp4"])

        needs_folder = interpret_command(
            "Upload all videos in the selected folder to YouTube", self.videos
        )
        self.assertFalse(needs_folder.ready_for_review)
        self.assertTrue(any("Choose a folder" in item for item in needs_folder.questions))

    def test_all_videos_to_one_platform_applies_platform_to_each_video(self) -> None:
        plan = interpret_command("Upload all videos to YouTube", self.videos)
        self.assertTrue(plan.ready_for_review, plan.questions)
        self.assertEqual(len(plan.tasks), 3)
        self.assertTrue(all(task.platform == "YouTube" for task in plan.tasks))

    def test_selected_videos_phrase_requires_matching_selection(self) -> None:
        plan = interpret_command(
            "Upload these two videos to both platforms", self.videos,
            selected_videos=[self.gta, self.travel],
        )
        self.assertTrue(plan.ready_for_review, plan.questions)
        self.assertEqual(len(plan.tasks), 4)

        mismatch = interpret_command(
            "Upload these two videos to YouTube", self.videos,
            selected_videos=[self.gta],
        )
        self.assertFalse(mismatch.ready_for_review)
        self.assertTrue(any("but 1 video is selected" in item for item in mismatch.questions))

    def test_filename_inside_caption_is_not_treated_as_another_video(self) -> None:
        plan = interpret_command(
            'Upload GTA.mp4 to YouTube with caption "Travel"', self.videos
        )
        self.assertTrue(plan.ready_for_review, plan.questions)
        self.assertEqual(len(plan.tasks), 1)
        self.assertEqual(plan.tasks[0].video.name, "GTA.mp4")


if __name__ == "__main__":
    unittest.main()
