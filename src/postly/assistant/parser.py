"""Predictable, offline command parsing with explicit ambiguity handling."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from postly.assistant.models import CommandPlan, PublishTask
from postly.library.models import VideoRecord


_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "1": 1, "2": 2, "3": 3, "4": 4, "5": 5,
}


@dataclass
class _Mention:
    start: int
    end: int
    choices: list[VideoRecord]


def interpret_command(
    command: str,
    videos: list[VideoRecord],
    *,
    selected_folder: str | None = None,
    selected_videos: list[VideoRecord] | None = None,
) -> CommandPlan:
    """Convert a plain-English instruction into a reviewable local plan.

    No network or language model is used. If a reference cannot be resolved
    unambiguously, the returned plan contains a clarification and no publish
    task for that reference.
    """
    plan = CommandPlan(command=command.strip())
    text = command.strip()
    if not text:
        plan.questions.append("Enter an instruction, such as: Upload GTA.mp4 to YouTube.")
        return plan
    if not re.search(r"\b(upload|publish|post)\b", text, re.IGNORECASE):
        plan.questions.append("Please start with Upload, Publish, or Post so I know what you want done.")

    scoped_videos = videos
    selected_folder_phrase = re.search(r"\bselected\s+folder\b", text, re.IGNORECASE)
    if selected_folder_phrase and selected_folder is None:
        plan.questions.append("Choose a folder in the assistant, then retry this command.")
        return plan

    latest = re.search(
        r"\blatest\s+(one|two|three|four|five|1|2|3|4|5)\s+videos?\b",
        text,
        re.IGNORECASE,
    )
    selected_phrase = re.search(
        r"\b(?:these|selected)\s+(?:(one|two|three|four|five|1|2|3|4|5)\s+)?videos?\b",
        text,
        re.IGNORECASE,
    )
    all_videos = re.search(r"\ball\s+(?:the\s+)?videos?\b", text, re.IGNORECASE)
    mentions = _find_mentions(text, scoped_videos)
    if latest:
        count = _NUMBER_WORDS[latest.group(1).lower()]
        chosen = sorted(scoped_videos, key=lambda item: item.modified_at, reverse=True)[:count]
        refs = [(video, None) for video in chosen]
        if not chosen:
            plan.questions.append("There are no scanned videos in this folder yet.")
            return plan
    elif selected_phrase:
        chosen = selected_videos or []
        requested_count = selected_phrase.group(1)
        if not chosen:
            plan.questions.append("Choose the video files with 'Choose videos', then retry this command.")
            return plan
        if requested_count and len(chosen) != _NUMBER_WORDS[requested_count.lower()]:
            selected_label = "video is" if len(chosen) == 1 else "videos are"
            plan.questions.append(
                f"This command says {requested_count} videos, but {len(chosen)} {selected_label} selected. "
                "Adjust the selection or change the command."
            )
            return plan
        refs = [(video, None) for video in chosen]
    elif all_videos:
        refs = [(video, None) for video in scoped_videos]
        if not refs:
            plan.questions.append("There are no scanned videos in this folder yet.")
            return plan
    else:
        if not mentions:
            plan.questions.append(
                "I couldn't match a video. Mention its filename, 'all videos', or 'latest three videos'."
            )
            return plan
        refs: list[tuple[VideoRecord | None, _Mention | None]] = []
        for mention in mentions:
            if len(mention.choices) == 1:
                refs.append((mention.choices[0], mention))
            else:
                options = ", ".join(
                    f"{video.name} ({Path(video.path).parent})" for video in mention.choices
                )
                plan.questions.append(
                    f"'{mention.choices[0].name}' matches more than one file: {options}. "
                    "Choose its folder in Video scope, then retry the command."
                )
                refs.append((None, mention))

    if re.search(r"\bboth\s+(?:social\s+)?platforms?\b", text, re.IGNORECASE):
        platform_matches = [(0, "YouTube"), (0, "Instagram")]
        spread_to_all = True
    else:
        platform_matches = _find_platforms(text)
        spread_to_all = bool(platform_matches) and (len(platform_matches) == 1 or not mentions)
        if len(platform_matches) > 1 and mentions:
            last_video_end = max(mention.end for mention in mentions)
            spread_to_all = all(position >= last_video_end for position, _ in platform_matches)

    if not platform_matches:
        plan.questions.append("Which platform should receive this video: YouTube, Instagram, or both?")

    assignments: dict[int, list[str]] = {index: [] for index in range(len(refs))}
    if platform_matches and spread_to_all:
        platforms = list(dict.fromkeys(platform for _, platform in platform_matches))
        for index in assignments:
            assignments[index] = platforms.copy()
    elif platform_matches:
        for position, platform in platform_matches:
            prior = [
                (index, ref_mention)
                for index, (_video, ref_mention) in enumerate(refs)
                if ref_mention is not None and ref_mention.start <= position
            ]
            if prior:
                index, _ = prior[-1]
                if platform not in assignments[index]:
                    assignments[index].append(platform)
            elif len(refs) == 1:
                assignments[0].append(platform)

    title = _quoted_value(text, "title")
    description = _quoted_value(text, "description")
    caption = _quoted_value(text, "caption")
    hashtags = list(dict.fromkeys(re.findall(r"#([\w]+)", text, re.UNICODE)))
    tags_text = _quoted_value(text, "tags?")
    tags = [item.strip() for item in tags_text.split(",") if item.strip()] if tags_text else []
    visibility_match = re.search(
        r"\b(?:as|visibility(?:\s+to)?)\s+(public|private|unlisted)\b",
        text,
        re.IGNORECASE,
    )
    visibility = visibility_match.group(1).title() if visibility_match else None
    reels = bool(re.search(r"\breels?\b", text, re.IGNORECASE))

    existing_pairs: set[tuple[str, str]] = set()
    for index, (video, _mention) in enumerate(refs):
        if video is None:
            continue
        targets = assignments[index]
        if not targets:
            if platform_matches:
                plan.questions.append(f"Which platform should receive {video.name}?")
            continue
        for platform in targets:
            pair = (video.path, platform)
            if pair in existing_pairs:
                continue
            existing_pairs.add(pair)
            plan.tasks.append(
                PublishTask(
                    video=video,
                    platform=platform,
                    visibility=visibility if platform == "YouTube" else None,
                    title=title or Path(video.name).stem if platform == "YouTube" else "",
                    description=description if platform == "YouTube" else "",
                    caption=caption if platform == "Instagram" else "",
                    hashtags=hashtags.copy() if platform == "Instagram" else [],
                    tags=tags.copy() if platform == "YouTube" else [],
                    reels=True if platform == "Instagram" else False,
                )
            )
    return plan


def _find_mentions(text: str, videos: list[VideoRecord]) -> list[_Mention]:
    matches: list[tuple[int, int, VideoRecord]] = []
    metadata_ranges = [
        (item.start(1), item.end())
        for item in re.finditer(
            r"\b(?:title|description|caption|tags?)\s*[:=]?\s*([\"']).*?\1",
            text,
            re.IGNORECASE | re.DOTALL,
        )
    ]
    for video in videos:
        variants = {video.name, Path(video.name).stem}
        for variant in variants:
            if not variant.strip():
                continue
            pattern = re.compile(rf"(?<![\w]){re.escape(variant)}(?![\w])", re.IGNORECASE)
            matches.extend(
                (item.start(), item.end(), video)
                for item in pattern.finditer(text)
                if item.start() == 0 or text[item.start() - 1] != "#"
                if not any(start <= item.start() < end for start, end in metadata_ranges)
            )
    matches.sort(key=lambda item: (item[0], item[1]))
    clusters: list[list[tuple[int, int, VideoRecord]]] = []
    for match in matches:
        if clusters and match[0] < max(entry[1] for entry in clusters[-1]):
            clusters[-1].append(match)
        else:
            clusters.append([match])
    mentions: list[_Mention] = []
    for cluster in clusters:
        longest = max(end - start for start, end, _ in cluster)
        best = [entry for entry in cluster if entry[1] - entry[0] == longest]
        choices = list({video.path: video for _, _, video in best}.values())
        mentions.append(_Mention(min(item[0] for item in cluster), max(item[1] for item in cluster), choices))
    return mentions


def _find_platforms(text: str) -> list[tuple[int, str]]:
    matches: list[tuple[int, str]] = []
    quoted_ranges = [
        (item.start(), item.end())
        for item in re.finditer(r"([\"']).*?\1", text, re.DOTALL)
    ]
    patterns = (
        (r"\b(?:youtube|yt)\b", "YouTube"),
        (r"\b(?:instagram|insta|ig|reels?)\b", "Instagram"),
    )
    for pattern, platform in patterns:
        matches.extend(
            (item.start(), platform)
            for item in re.finditer(pattern, text, re.IGNORECASE)
            if (item.start() == 0 or text[item.start() - 1] != "#")
            and not any(start <= item.start() < end for start, end in quoted_ranges)
        )
    return sorted(matches)


def _quoted_value(text: str, field_name: str) -> str:
    match = re.search(
        rf"\b{field_name}\s*[:=]?\s*([\"'])(.*?)\1",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    return match.group(2).strip() if match else ""
