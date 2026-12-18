#!/usr/bin/env python3
"""Tests for music-discovery inbox URL verification and slim."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from slim_inbox_for_synthesis import build_music_synthesis_inbox  # noqa: E402
from verify_music_inbox_urls import (  # noqa: E402
    extract_bandcamp_cover,
    extract_microlink_image,
    extract_og_image,
    looks_like_bot_wall,
    pick_deezer_album,
    pick_itunes_album,
    pick_musicbrainz_release,
    pick_youtube_music_playlist,
    release_titles_match,
    simplify_release_title,
    verified_mode_shortfalls,
    verify_music_item,
    youtube_search_queries,
    ytm_album_hits,
)


BANDCAMP_HTML = """
<html><head>
<meta property="og:image" content="https://f4.bcbits.com/img/a999_10.jpg">
</head></html>
"""
BOT_WALL_HTML = "<html><body>Just a moment</body></html>" + ("x" * 2900)


class TestExtractOgImage(unittest.TestCase):
    def test_property_then_content(self) -> None:
        self.assertEqual(
            extract_og_image(BANDCAMP_HTML),
            "https://f4.bcbits.com/img/a999_10.jpg",
        )

    def test_content_then_property(self) -> None:
        html = '<meta content="https://f4.bcbits.com/img/a1.jpg" property="og:image">'
        self.assertEqual(extract_og_image(html), "https://f4.bcbits.com/img/a1.jpg")

    def test_image_src_and_bcbits_fallbacks(self) -> None:
        html = '<link rel="image_src" href="https://f4.bcbits.com/img/a111_16.jpg">'
        self.assertEqual(
            extract_bandcamp_cover(html),
            "https://f4.bcbits.com/img/a111_10.jpg",
        )
        html = "background:url(https://f4.bcbits.com/img/a222_5.jpg)"
        self.assertEqual(
            extract_bandcamp_cover(html),
            "https://f4.bcbits.com/img/a222_10.jpg",
        )


class TestBotWallAndMatching(unittest.TestCase):
    def test_tiny_challenge_html_is_bot_wall(self) -> None:
        self.assertTrue(looks_like_bot_wall(BOT_WALL_HTML))
        self.assertFalse(looks_like_bot_wall(BANDCAMP_HTML))

    def test_release_titles_distinguish_part_numbers(self) -> None:
        self.assertTrue(release_titles_match("Expanding Time", "Expanding Time - EP"))
        self.assertTrue(release_titles_match("Repercussions Part 2", "Repercussions Part 2 - EP"))
        self.assertFalse(release_titles_match("Repercussions Part 2", "Repercussions Part 1 - EP"))

    def test_microlink_extracts_bandcamp_cover(self) -> None:
        payload = {
            "status": "success",
            "data": {
                "image": {
                    "url": "https://f4.bcbits.com/img/a0676472179_5.jpg",
                    "width": 700,
                    "height": 700,
                }
            },
        }
        self.assertEqual(
            extract_microlink_image(payload),
            "https://f4.bcbits.com/img/a0676472179_10.jpg",
        )
        self.assertIsNone(extract_microlink_image({"status": "fail"}))

    def test_musicbrainz_picks_title_matched_release(self) -> None:
        rows = [
            {
                "id": "mbid-warious2",
                "title": "WARIOUS2",
                "artist-credit": [{"name": "Various Artists", "joinphrase": ""}],
                "release-group": {"id": "rg-warious2"},
            }
        ]
        picked = pick_musicbrainz_release(rows, "Various Artists", "WARIOUS2")
        self.assertEqual(picked["id"], "mbid-warious2")

    def test_simplify_release_strips_catalog_brackets(self) -> None:
        self.assertEqual(
            simplify_release_title(
                "Pockets Of Light Double Album (HM024) [BALEARIC, ELECTRONIC, AMBIENT]"
            ),
            "Pockets Of Light Double Album",
        )

    def test_youtube_music_picks_official_album_playlist(self) -> None:
        payload = {
            "contents": {
                "musicCardShelfRenderer": {
                    "title": {"runs": [{"text": "Faith"}]},
                    "subtitle": {"runs": [{"text": "Album • Purelink"}]},
                    "buttons": [
                        {
                            "buttonRenderer": {
                                "command": {
                                    "watchPlaylistEndpoint": {
                                        "playlistId": "OLAK5uy_purelinkfaith"
                                    }
                                }
                            }
                        }
                    ],
                }
            }
        }
        hits = ytm_album_hits(payload)
        self.assertEqual(hits[0]["playlist_id"], "OLAK5uy_purelinkfaith")
        self.assertEqual(
            pick_youtube_music_playlist(hits, "Purelink", "Faith"),
            "https://music.youtube.com/playlist?list=OLAK5uy_purelinkfaith",
        )
        self.assertIsNone(pick_youtube_music_playlist(hits, "Other Act", "Other LP"))

    def test_youtube_queries_add_presents_presenter(self) -> None:
        queries = youtube_search_queries(
            "Heavenly Recordings",
            "Colleen ‘Cosmo’ Murphy presents Balearic Breakfast: Volume 3&4",
        )
        self.assertTrue(any("Balearic Breakfast" in q for q in queries))
        self.assertTrue(any(q.lower().startswith("colleen") for q in queries))


class TestVerifyMusicInboxItem(unittest.TestCase):
    def test_live_bandcamp_hydrates_cover_even_if_model_cover_is_dead(self) -> None:
        item = {
            "artist": "Test",
            "release": "EP",
            "bandcamp_url": "https://example.bandcamp.com/album/ep",
            "cover_url": "https://f4.bcbits.com/img/invented.jpg",
            "youtube_url": "https://www.youtube.com/playlist?list=dead",
            "dig_url": "https://example.bandcamp.com/album/other",
        }

        def fake_fetch(url: str, *, session=None, **_kwargs):  # noqa: ANN001
            if "invented" in url or "playlist" in url:
                return 404, "", ""
            if "album/other" in url:
                return 200, "<html></html>", ""
            if "album/ep" in url:
                return 200, BANDCAMP_HTML, ""
            return 200, "", ""

        with patch("verify_music_inbox_urls.fetch_html", side_effect=fake_fetch):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        self.assertTrue(result["verified"])
        self.assertEqual(result["cover_url"], "https://f4.bcbits.com/img/a999_10.jpg")
        self.assertIsNone(result["youtube_url"])
        self.assertEqual(result["url_live"], "live")
        self.assertEqual(result["url_field_status"]["cover_url"], "from_bandcamp_html")

    def test_missing_youtube_is_hydrated_from_youtube_music(self) -> None:
        item = {
            "artist": "Purelink",
            "release": "Faith",
            "bandcamp_url": "https://purelink.bandcamp.com/album/faith",
            "cover_url": "",
            "youtube_url": None,
        }
        ytm = "https://music.youtube.com/playlist?list=OLAK5uy_purelinkfaith"

        with (
            patch("verify_music_inbox_urls.fetch_html", return_value=(200, BANDCAMP_HTML, "")),
            patch("verify_music_inbox_urls.lookup_youtube_music_album", return_value=ytm),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        self.assertTrue(result["verified"])
        self.assertEqual(result["youtube_url"], ytm)
        self.assertEqual(result["url_field_status"]["youtube_url"], "from_youtube_music")

    def test_bot_wall_uses_microlink_bandcamp_cover(self) -> None:
        item = {
            "artist": "Purelink",
            "release": "Faith",
            "bandcamp_url": "https://purelink.bandcamp.com/album/faith",
            "cover_url": "",
        }
        cover = "https://f4.bcbits.com/img/a1878222548_10.jpg"

        # Cover Art Archive is tried first; Microlink only when it has nothing.
        with (
            patch("verify_music_inbox_urls.fetch_html", return_value=(200, BOT_WALL_HTML, "")),
            patch("verify_music_inbox_urls.lookup_microlink_cover", return_value=cover),
            patch(
                "verify_music_inbox_urls.lookup_coverartarchive_cover", return_value=None
            ) as caa,
            patch("verify_music_inbox_urls.lookup_itunes_cover", return_value=None),
            patch("verify_music_inbox_urls.lookup_deezer_cover", return_value=None),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        caa.assert_called_once()
        self.assertTrue(result["verified"])
        self.assertEqual(result["cover_url"], cover)
        self.assertEqual(result["url_field_status"]["cover_url"], "from_microlink")
        self.assertIn("bot wall", result["url_verify_notes"])

    def test_bot_wall_falls_back_to_cover_art_archive(self) -> None:
        item = {
            "artist": "bookworms",
            "release": "depth perceptions",
            "bandcamp_url": "https://bookworms.bandcamp.com/album/depth-perceptions",
            "cover_url": "",
        }
        caa_url = "https://archive.org/download/mbid-abc/front-500.jpg"

        with (
            patch("verify_music_inbox_urls.fetch_html", return_value=(200, BOT_WALL_HTML, "")),
            patch("verify_music_inbox_urls.lookup_microlink_cover", return_value=None),
            patch(
                "verify_music_inbox_urls.lookup_coverartarchive_cover",
                return_value=caa_url,
            ),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        self.assertTrue(result["verified"])
        self.assertEqual(result["cover_url"], caa_url)
        self.assertEqual(result["url_field_status"]["cover_url"], "from_coverartarchive")

    def test_bot_wall_tries_cover_art_archive_before_microlink(self) -> None:
        item = {
            "artist": "bookworms",
            "release": "depth perceptions",
            "bandcamp_url": "https://bookworms.bandcamp.com/album/depth-perceptions",
            "cover_url": "",
        }
        caa_url = "https://archive.org/download/mbid-abc/front-500.jpg"
        with (
            patch("verify_music_inbox_urls.fetch_html", return_value=(200, BOT_WALL_HTML, "")),
            patch("verify_music_inbox_urls.lookup_microlink_cover") as microlink,
            patch(
                "verify_music_inbox_urls.lookup_coverartarchive_cover", return_value=caa_url
            ),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        microlink.assert_not_called()  # quota saved for albums CAA does not know
        self.assertEqual(result["cover_url"], caa_url)

    def test_microlink_is_skipped_after_first_429(self) -> None:
        import verify_music_inbox_urls as vmi

        session = MagicMock()
        calls: list[str] = []

        def fake_json(url, **_kwargs):  # noqa: ANN001
            calls.append(url)
            return 429, None, "HTTP 429"

        vmi._microlink_exhausted = False
        try:
            with patch("verify_music_inbox_urls.fetch_json", side_effect=fake_json), patch(
                "verify_music_inbox_urls.log"
            ):
                for n in range(5):
                    self.assertIsNone(
                        vmi.lookup_microlink_cover(
                            f"https://x.bandcamp.com/album/a{n}", session=session, sleep_ms=0
                        )
                    )
            self.assertEqual(len(calls), 1)
        finally:
            vmi._microlink_exhausted = False

    def test_verify_items_resets_microlink_flag(self) -> None:
        import verify_music_inbox_urls as vmi

        vmi._microlink_exhausted = True
        with patch("verify_music_inbox_urls.verify_music_item"), patch(
            "verify_music_inbox_urls.log"
        ):
            vmi.verify_music_items([], sleep_ms=0)
        self.assertFalse(vmi._microlink_exhausted)

    def test_microlink_uses_paid_endpoint_when_key_set(self) -> None:
        import os

        import verify_music_inbox_urls as vmi

        with patch.dict(os.environ, {"MICROLINK_API_KEY": "dummy-key"}):
            url, headers = vmi.microlink_endpoint()
        self.assertEqual(url, vmi.MICROLINK_PRO_URL)
        self.assertEqual(headers, {"x-api-key": "dummy-key"})
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MICROLINK_API_KEY", None)
            url, headers = vmi.microlink_endpoint()
        self.assertEqual(url, vmi.MICROLINK_URL)
        self.assertEqual(headers, {})

    def test_live_bandcamp_without_cover_is_unverified(self) -> None:
        item = {
            "artist": "Test",
            "release": "EP",
            "bandcamp_url": "https://example.bandcamp.com/album/ep",
            "cover_url": "",
        }

        def fake_fetch(url: str, *, session=None, **_kwargs):  # noqa: ANN001
            return 200, "<html><head><title>No cover</title></head></html>", ""

        with (
            patch("verify_music_inbox_urls.fetch_html", side_effect=fake_fetch),
            patch("verify_music_inbox_urls.lookup_microlink_cover", return_value=None),
            patch("verify_music_inbox_urls.lookup_coverartarchive_cover", return_value=None),
            patch("verify_music_inbox_urls.lookup_itunes_cover", return_value=None),
            patch("verify_music_inbox_urls.lookup_deezer_cover", return_value=None),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        self.assertFalse(result["verified"])
        self.assertEqual(result["cover_url"], "")

    def test_dead_bandcamp_is_unverified(self) -> None:
        item = {
            "artist": "Test",
            "release": "EP",
            "bandcamp_url": "https://example.bandcamp.com/album/missing",
            "cover_url": "https://f4.bcbits.com/img/a1.jpg",
        }

        def fake_fetch(url: str, *, session=None, **_kwargs):  # noqa: ANN001
            return 404, "", ""

        with patch("verify_music_inbox_urls.fetch_html", side_effect=fake_fetch):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)

        self.assertFalse(result["verified"])
        self.assertEqual(result["url_live"], "dead")
        self.assertIn("404", result["url_verify_notes"])


class TestSlimMusicInbox(unittest.TestCase):
    def test_keeps_verified_only(self) -> None:
        raw = {
            "date": "2026-08-14",
            "model": "gpt-5.4",
            "inbox_dir": "inbox/music-discovery",
            "items": [
                {
                    "id": "a",
                    "topic_ids": ["featured"],
                    "artist": "Live Act",
                    "release": "One",
                    "verified": True,
                    "bandcamp_url": "https://a.bandcamp.com/album/one",
                    "youtube_url": "https://youtube.com/playlist?list=1",
                },
                {
                    "id": "b",
                    "topic_ids": ["featured"],
                    "artist": "Dead Act",
                    "release": "Two",
                    "verified": False,
                },
                {
                    "id": "c",
                    "topic_ids": ["more_listening"],
                    "artist": "Extra",
                    "release": "Three",
                    "verified": True,
                    "bandcamp_url": "https://c.bandcamp.com/album/three",
                },
            ],
        }
        topics = {
            "topics": [
                {"id": "featured", "enabled": True, "max_items": 6, "slim_cap": 12},
                {"id": "more_listening", "enabled": True, "max_items": 4, "slim_cap": 8},
            ]
        }
        payload = build_music_synthesis_inbox(raw, topics_cfg=topics)
        ids = {item["id"] for item in payload["items"]}
        self.assertEqual(ids, {"a", "c"})
        self.assertEqual(payload["verified_count"], 2)
        self.assertEqual(payload["section_counts"]["featured"], 1)
        self.assertEqual(payload["section_counts"]["more_listening"], 1)


if __name__ == "__main__":
    unittest.main()


class TestStoreCoverFallbacks(unittest.TestCase):
    """iTunes / Deezer covers when Bandcamp is walled and MusicBrainz/Microlink fail (2026-12-18)."""

    def test_itunes_match_strips_ep_suffix(self) -> None:
        rows = [
            {"artistName": "Other", "collectionName": "Don't Get Me Wrong - EP"},
            {"artistName": "Dazion", "collectionName": "Don't Get Me Wrong - EP"},
        ]
        row = pick_itunes_album(rows, "Dazion", "Don't Get Me Wrong EP")
        self.assertEqual(row["artistName"], "Dazion")

    def test_itunes_rejects_wrong_artist(self) -> None:
        rows = [{"artistName": "Evening Glow", "collectionName": "Perfect Harmony - EP"}]
        self.assertIsNone(
            pick_itunes_album(rows, "Guy Contact & Solar Suite", "Perfect Harmony EP")
        )

    def test_deezer_match(self) -> None:
        rows = [{"artist": {"name": "E Ruscha V"}, "title": "Who Are You", "cover_xl": "x"}]
        self.assertIsNotNone(pick_deezer_album(rows, "E Ruscha V", "Who Are You"))

    def test_itunes_cover_upscaled(self) -> None:
        import verify_music_inbox_urls as vmi

        payload = {
            "results": [
                {
                    "artistName": "Jeremy Young",
                    "collectionName": "Cablcar",
                    "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/a/b/100x100bb.jpg",
                }
            ]
        }
        with (
            patch("verify_music_inbox_urls.fetch_json", return_value=(200, payload, "")),
            patch(
                "verify_music_inbox_urls.follow_image_url",
                side_effect=lambda url, **_k: (True, url, ""),
            ),
        ):
            url = vmi.lookup_itunes_cover("Jeremy Young", "Cablcar", session=MagicMock(), sleep_ms=0)
        self.assertEqual(url, "https://is1-ssl.mzstatic.com/image/thumb/a/b/600x600bb.jpg")

    def test_bot_wall_uses_itunes_before_microlink(self) -> None:
        item = {
            "artist": "Jeremy Young",
            "release": "Cablcar",
            "bandcamp_url": "https://jeremyyoung.bandcamp.com/album/cablcar",
            "cover_url": "",
        }
        art = "https://is1-ssl.mzstatic.com/image/thumb/a/b/600x600bb.jpg"
        with (
            patch("verify_music_inbox_urls.fetch_html", return_value=(200, BOT_WALL_HTML, "")),
            patch("verify_music_inbox_urls.lookup_coverartarchive_cover", return_value=None),
            patch("verify_music_inbox_urls.lookup_itunes_cover", return_value=art),
            patch("verify_music_inbox_urls.lookup_microlink_cover") as microlink,
            patch("verify_music_inbox_urls.lookup_youtube_music_album", return_value=None),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=0)
        microlink.assert_not_called()
        self.assertTrue(result["verified"])
        self.assertEqual(result["url_field_status"]["cover_url"], "from_itunes")

    def test_musicbrainz_retries_503_twice(self) -> None:
        import verify_music_inbox_urls as vmi

        responses = [(503, None, "HTTP 503"), (503, None, "HTTP 503"), (200, {"releases": []}, "")]
        with (
            patch("verify_music_inbox_urls.fetch_json", side_effect=responses) as fj,
            patch("verify_music_inbox_urls.time.sleep"),
        ):
            vmi.lookup_coverartarchive_cover("A", "B", session=MagicMock(), sleep_ms=0)
        self.assertEqual(fj.call_count, 3)


class TestVerifiedModeShortfalls(unittest.TestCase):
    def test_two_home_is_short(self) -> None:
        items = [{"mode": "club", "verified": True}] * 6 + [
            {"mode": "home", "verified": True}
        ] * 2 + [{"mode": "home", "verified": False}] * 4
        self.assertEqual(verified_mode_shortfalls(items), {"home": 2})

    def test_balanced_pool_passes(self) -> None:
        items = [{"mode": "club", "verified": True}] * 3 + [{"mode": "home", "verified": True}] * 3
        self.assertEqual(verified_mode_shortfalls(items), {})


class TestBotWallRetry(unittest.TestCase):
    """2026-12-18: an invented Bandcamp URL 'verified' because the bot wall answers 200."""

    ITEM = {
        "artist": "Reptant",
        "release": "Return To Planet X'trapolis",
        "bandcamp_url": "https://reptant-the-lizard.bandcamp.com/album/return-to-planet-xtrapolis-2",
        "cover_url": "",
    }

    def test_wall_then_real_404_is_unverified(self) -> None:
        pages = [(200, BOT_WALL_HTML, ""), (404, "<html>" + "x" * 40000, "")]
        with (
            patch("verify_music_inbox_urls.fetch_html", side_effect=pages) as fh,
            patch("verify_music_inbox_urls.lookup_coverartarchive_cover") as caa,
            patch("verify_music_inbox_urls.time.sleep"),
        ):
            result = verify_music_item(dict(self.ITEM), session=MagicMock(), sleep_ms=200)
        self.assertEqual(fh.call_count, 2)
        caa.assert_not_called()
        self.assertFalse(result["verified"])
        self.assertIn("HTTP 404", result["url_verify_notes"])

    def test_wall_then_real_page_uses_bandcamp_cover(self) -> None:
        pages = [(200, BOT_WALL_HTML, ""), (200, BANDCAMP_HTML + "x" * 30000, "")]
        with (
            patch("verify_music_inbox_urls.fetch_html", side_effect=pages),
            patch("verify_music_inbox_urls.lookup_youtube_music_album", return_value=None),
            patch("verify_music_inbox_urls.time.sleep"),
        ):
            result = verify_music_item(dict(self.ITEM), session=MagicMock(), sleep_ms=200)
        self.assertTrue(result["verified"])
        self.assertEqual(result["url_field_status"]["cover_url"], "from_bandcamp_html")

    def test_wall_every_try_is_noted_and_falls_back(self) -> None:
        art = "https://archive.org/download/mbid-abc/front-500.jpg"
        with (
            patch(
                "verify_music_inbox_urls.fetch_html", return_value=(200, BOT_WALL_HTML, "")
            ) as fh,
            patch("verify_music_inbox_urls.lookup_coverartarchive_cover", return_value=art),
            patch("verify_music_inbox_urls.lookup_youtube_music_album", return_value=None),
            patch("verify_music_inbox_urls.time.sleep"),
        ):
            result = verify_music_item(dict(self.ITEM), session=MagicMock(), sleep_ms=200)
        self.assertEqual(fh.call_count, 3)  # first try + 2 retries
        self.assertTrue(result["verified"])
        self.assertIn("page not confirmed", result["url_verify_notes"])

    def test_walled_bandcamp_dig_url_that_is_404_is_cleared(self) -> None:
        item = dict(self.ITEM)
        item["bandcamp_url"] = "https://real.bandcamp.com/album/ok"
        item["dig_url"] = "https://reptant-the-lizard.bandcamp.com/album/the-new-adaptive-lacerta"

        def fake_fetch(url, *, session=None, **_kwargs):  # noqa: ANN001
            if "real.bandcamp" in url:
                return 200, BANDCAMP_HTML + "x" * 30000, ""
            fake_fetch.dig_calls += 1
            if fake_fetch.dig_calls == 1:
                return 200, BOT_WALL_HTML, ""
            return 404, "<html>" + "x" * 40000, ""

        fake_fetch.dig_calls = 0
        with (
            patch("verify_music_inbox_urls.fetch_html", side_effect=fake_fetch),
            patch("verify_music_inbox_urls.lookup_youtube_music_album", return_value=None),
            patch("verify_music_inbox_urls.time.sleep"),
        ):
            result = verify_music_item(item, session=MagicMock(), sleep_ms=200)
        self.assertTrue(result["verified"])
        self.assertEqual(result["dig_url"], "")
        self.assertIn("dig_url: HTTP 404", result["url_verify_notes"])
