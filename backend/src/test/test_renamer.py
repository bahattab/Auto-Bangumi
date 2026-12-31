"""Tests for Renamer: gen_path, single-file / collection rename, rename flow."""

from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from module.conf import settings
from module.downloader import DownloadClient, RenameOutcome, RenameResult
from module.manager.renamer import PreparedMediaRename, Renamer
from module.models import EpisodeFile, Notification, RenameOperation, SubtitleFile
from module.parser.analyser import torrent_parser

# ---------------------------------------------------------------------------
# gen_path
# ---------------------------------------------------------------------------


class TestGenPath:
    def test_pn_method(self):
        """pn method: {title} S{ss}E{ee}{suffix}"""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E05.mkv"

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            (
                "[金牌得主].Medalist.S01E01.2025.1080p.DSNP.WEB-DL.H264.AAC-CMCTV.mkv",
                "Medalist S01E01.mkv",
            ),
            ("Medalist.S01E02.1080p.mkv", "Medalist S01E02.mkv"),
            ("Dr.STONE.S02E12.5.1080p.mkv", "Dr.STONE S02E12.5.mkv"),
            ("Title. S01EP12.25.mkv", "Title. S01E12.25.mkv"),
            ("[Sub][.hack][03].mkv", ".hack S01E03.mkv"),
        ],
    )
    def test_pn_dotted_episode(self, filename, expected):
        """#1155: years and resolutions are not episode numbers; real decimal episodes
        must be kept.
        """
        ep = torrent_parser(filename)
        assert ep is not None
        assert Renamer.gen_path(ep, "金牌得主", method="pn") == expected

    def test_advance_method(self):
        """advance method: {bangumi_name} S{ss}E{ee}{suffix}"""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=2, episode=12, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="advance")
        assert result == "Bangumi Name S02E12.mkv"

    def test_title_reserved_characters_kept_verbatim(self):
        """Titles parsed from existing files on disk are kept as is: extra sanitizing
        would mass-rename existing seeding libraries containing characters like ":"
        after upgrade.
        """
        ep = EpisodeFile(
            media_path="old.mkv",
            title="Re:Zero Season 2",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "Re:Zero Season 2 S01E05.mkv"

    def test_none_method(self):
        """none method: returns original media_path unchanged."""
        ep = EpisodeFile(
            media_path="original/path/file.mkv",
            title="Test",
            season=1,
            episode=1,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi", method="none")
        assert result == "original/path/file.mkv"

    def test_subtitle_none_method(self):
        """subtitle_none: returns original path unchanged."""
        sub = SubtitleFile(
            media_path="sub.ass",
            title="Test",
            season=1,
            episode=1,
            language="zh",
            suffix=".ass",
        )
        result = Renamer.gen_path(sub, "Bangumi", method="subtitle_none")
        assert result == "sub.ass"

    def test_subtitle_pn_method(self):
        """subtitle_pn: {title} S{ss}E{ee}.{language}{suffix}"""
        sub = SubtitleFile(
            media_path="sub.ass",
            title="My Anime",
            season=1,
            episode=3,
            language="zh",
            suffix=".ass",
        )
        result = Renamer.gen_path(sub, "Bangumi", method="pn")
        assert result == "My Anime S01E03.zh.ass"

    def test_subtitle_advance_method(self):
        """subtitle_advance: {bangumi_name} S{ss}E{ee}.{language}{suffix}"""
        sub = SubtitleFile(
            media_path="sub.srt",
            title="My Anime",
            season=2,
            episode=7,
            language="zh-tw",
            suffix=".srt",
        )
        result = Renamer.gen_path(sub, "Bangumi Name", method="advance")
        assert result == "Bangumi Name S02E07.zh-tw.srt"

    def test_zero_padding_single_digit(self):
        """Season and episode < 10 get zero-padded."""
        ep = EpisodeFile(
            media_path="old.mkv", title="Test", season=1, episode=9, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Test", method="pn")
        assert "S01E09" in result

    def test_no_padding_double_digit(self):
        """Season and episode >= 10 are NOT zero-padded."""
        ep = EpisodeFile(
            media_path="old.mkv", title="Test", season=10, episode=12, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Test", method="pn")
        assert "S10E12" in result

    def test_unknown_method_returns_original(self):
        """Unknown method returns original media_path."""
        ep = EpisodeFile(
            media_path="original.mkv", title="Test", season=1, episode=1, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Test", method="invalid_method")
        assert result == "original.mkv"

    def test_mp4_suffix(self):
        """Works with .mp4 suffix too."""
        ep = EpisodeFile(
            media_path="old.mp4", title="Test", season=1, episode=1, suffix=".mp4"
        )
        result = Renamer.gen_path(ep, "Test", method="pn")
        assert result.endswith(".mp4")


# ---------------------------------------------------------------------------
# gen_path for movies
# ---------------------------------------------------------------------------


class TestGenPathFractionalEpisode:
    """Half episodes such as recap specials (12.5) must keep the decimal, or they
    overwrite the integer episode of the same season (#667).
    """

    def test_pn_keeps_fraction(self):
        ep = EpisodeFile(
            media_path="old.mkv",
            title="My Anime",
            season=1,
            episode=12.5,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E12.5.mkv"

    def test_fraction_below_ten_zero_padded(self):
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=9.5, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E09.5.mkv"

    def test_offset_applies_to_fraction(self):
        ep = EpisodeFile(
            media_path="old.mkv",
            title="My Anime",
            season=1,
            episode=13.5,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn", episode_offset=-1)
        assert result == "My Anime S01E12.5.mkv"

    def test_integer_valued_float_formats_as_int(self):
        ep = EpisodeFile(
            media_path="old.mkv",
            title="My Anime",
            season=1,
            episode=12.0,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E12.mkv"


class TestGenPathMovie:
    """episode_type='movie' bypasses SxxExx numbering entirely, producing a
    'Title (Year).ext' layout instead."""

    def test_advance_method_uses_bangumi_name(self):
        ep = EpisodeFile(
            media_path="raw.mkv",
            title="Your Name",
            season=1,
            episode=1,
            suffix=".mkv",
            episode_type="movie",
        )
        result = Renamer.gen_path(ep, "天气之子 (2019)", method="advance")
        assert result == "天气之子 (2019).mkv"

    def test_pn_method_uses_file_title(self):
        ep = EpisodeFile(
            media_path="raw.mkv",
            title="Tenki no Ko",
            season=1,
            episode=1,
            suffix=".mkv",
            episode_type="movie",
        )
        result = Renamer.gen_path(ep, "天气之子 (2019)", method="pn")
        assert result == "Tenki no Ko.mkv"

    def test_subtitle_advance_method(self):
        sub = SubtitleFile(
            media_path="raw.ass",
            title="Tenki no Ko",
            season=1,
            episode=1,
            language="zh",
            suffix=".ass",
            episode_type="movie",
        )
        result = Renamer.gen_path(sub, "天气之子 (2019)", method="advance")
        assert result == "天气之子 (2019).zh.ass"

    def test_gen_path_movie_group_tag_enabled_keeps_clean_name(self):
        """group_tag does not affect renamed file names (only qB RSS rule names)."""
        ep = EpisodeFile(
            media_path="raw.mkv",
            group="Lilith-Raws",
            title="Tenki no Ko",
            season=1,
            episode=1,
            suffix=".mkv",
            episode_type="movie",
        )
        with patch.object(settings.bangumi_manage, "group_tag", True):
            result = Renamer.gen_path(ep, "天气之子 (2019)", method="advance")
        assert result == "天气之子 (2019).mkv"

    def test_none_method_returns_original_path(self):
        ep = EpisodeFile(
            media_path="original/path/movie.mkv",
            title="Tenki no Ko",
            season=1,
            episode=1,
            suffix=".mkv",
            episode_type="movie",
        )
        result = Renamer.gen_path(ep, "天气之子 (2019)", method="none")
        assert result == "original/path/movie.mkv"


# ---------------------------------------------------------------------------
# gen_path with group_tag
# ---------------------------------------------------------------------------


class TestGenPathGroupTagStability:
    """group_tag only affects qB RSS rule names (rule_name in downloader/path.py) and is
    never written into renamed file names: file names in existing seeding libraries must
    stay stable after upgrade, or a whole-library mass rename breaks Plex/Jellyfin
    indexes and cross-seed/hardlinks.
    """

    def test_gen_path_group_tag_enabled_pn_no_prefix(self):
        """The pn method adds no "[Group] " prefix even with group_tag enabled."""
        ep = EpisodeFile(
            media_path="old.mkv",
            group="SubGroup",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        with patch.object(settings.bangumi_manage, "group_tag", True):
            result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E05.mkv"

    def test_gen_path_group_tag_enabled_advance_no_prefix(self):
        """The advance method adds no prefix even with group_tag enabled."""
        ep = EpisodeFile(
            media_path="old.mkv",
            group="SubGroup",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        with patch.object(settings.bangumi_manage, "group_tag", True):
            result = Renamer.gen_path(ep, "Bangumi Name", method="advance")
        assert result == "Bangumi Name S01E05.mkv"

    def test_gen_path_group_tag_enabled_subtitle_methods_no_prefix(self):
        """subtitle_pn/subtitle_advance add no prefix even with group_tag enabled."""
        sub = SubtitleFile(
            media_path="sub.ass",
            group="SubGroup",
            title="My Anime",
            season=1,
            episode=5,
            language="zh",
            suffix=".ass",
        )
        with patch.object(settings.bangumi_manage, "group_tag", True):
            result = Renamer.gen_path(sub, "Bangumi Name", method="pn")
        assert result == "My Anime S01E05.zh.ass"

    def test_gen_path_group_tag_disabled_no_prefix(self):
        """No prefix either with group_tag disabled."""
        ep = EpisodeFile(
            media_path="old.mkv",
            group="SubGroup",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        with patch.object(settings.bangumi_manage, "group_tag", False):
            result = Renamer.gen_path(ep, "Bangumi Name", method="pn")
        assert result == "My Anime S01E05.mkv"

    def test_gen_path_group_tag_enabled_none_method_returns_original(self):
        """The none/subtitle_none methods always return the path unchanged, regardless
        of group_tag.
        """
        ep = EpisodeFile(
            media_path="original/path/file.mkv",
            group="SubGroup",
            title="Test",
            season=1,
            episode=1,
            suffix=".mkv",
        )
        with patch.object(settings.bangumi_manage, "group_tag", True):
            result = Renamer.gen_path(ep, "Bangumi", method="none")
        assert result == "original/path/file.mkv"


# ---------------------------------------------------------------------------
# single-file torrent (rename() → _process_single_torrent)
# ---------------------------------------------------------------------------


class TestRenameSingleFile:
    """Behaviour of a single-file torrent through the production path rename() (migrated
    from the old rename_file test).
    """

    SAVE_PATH = "/downloads/Bangumi/My Anime/Season 1"

    @pytest.fixture
    def renamer(self, mock_qb_client):
        """Create Renamer with mocked internals."""
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            mock_settings.bangumi_manage.remove_bad_torrent = False
            mock_settings.plugins.slots.rename_strategy = "pn"
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client
        return Renamer(client)

    async def _rename(
        self,
        renamer,
        ep,
        *,
        media_path="old.mkv",
        method="pn",
        _hash="hash123",
        tags="",
        remove_bad_torrent=False,
    ) -> list[Notification]:
        renamer.client.client.torrents_info.return_value = [
            {
                "hash": _hash,
                "name": "[Sub] My Anime - 05.mkv",
                "save_path": self.SAVE_PATH,
                "tags": tags,
            }
        ]
        renamer.client.client.torrents_files.return_value = [
            {"name": media_path, "size": 1}
        ]
        with (
            patch.object(renamer._parser, "torrent_parser", return_value=ep),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value={_hash: (0, "episode")}),
            ),
            patch("module.manager.renamer.settings") as mock_settings,
            patch("module.downloader.path.settings") as mock_path_settings,
        ):
            mock_settings.plugins.slots.rename_strategy = method
            mock_settings.bangumi_manage.remove_bad_torrent = remove_bad_torrent
            mock_path_settings.downloader.path = "/downloads/Bangumi"
            return await renamer.rename()

    async def test_successful_rename(self, renamer):
        """Parse, build the new path, rename and return a Notification."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        renamer.client.client.torrents_rename_file.return_value = True
        result = await self._rename(renamer, ep)

        assert len(result) == 1
        assert isinstance(result[0], Notification)
        assert result[0].official_title == "My Anime"
        assert result[0].season == 1
        assert result[0].episode == 5
        renamer.client.client.torrents_rename_file.assert_awaited_once_with(
            torrent_hash="hash123",
            old_path="old.mkv",
            new_path="My Anime S01E05.mkv",
            verify=True,
        )

    async def test_fractional_episode_notification_keeps_fraction(self, renamer):
        """The episode in the notification keeps its decimal after renaming a half
        episode (#667).
        """
        ep = EpisodeFile(
            media_path="old.mkv",
            title="My Anime",
            season=1,
            episode=12.5,
            suffix=".mkv",
        )
        renamer.client.client.torrents_rename_file.return_value = True
        result = await self._rename(renamer, ep)

        assert len(result) == 1
        assert result[0].episode == 12.5

    async def test_successful_rename_adds_renamed_tag(self, renamer):
        """Tag the torrent ab:renamed after a successful rename so external scripts can
        detect it (#147).
        """
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        renamer.client.client.torrents_rename_file.return_value = True
        await self._rename(renamer, ep)

        renamer.client.client.add_tag.assert_awaited_once_with("hash123", "ab:renamed")

    async def test_conformant_file_adds_renamed_tag(self, renamer):
        """A file name already matching the target (e.g. rescanned after restart) also
        counts as processed; add the tag.
        """
        ep = EpisodeFile(
            media_path="My Anime S01E05.mkv",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        result = await self._rename(renamer, ep, media_path="My Anime S01E05.mkv")

        # done on first processing; the download-complete notification is still sent
        # (#1082)
        assert result == [Notification(official_title="My Anime", season=1, episode=5)]
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.add_tag.assert_awaited_once_with("hash123", "ab:renamed")

    async def test_existing_renamed_tag_not_re_added(self, renamer):
        await renamer._mark_renamed("hash123", "ab:42, ab:renamed")

        renamer.client.client.add_tag.assert_not_awaited()

    async def test_renamed_torrent_is_skipped(self, renamer):
        """Torrents already tagged ab:renamed are skipped in rename() and not tagged
        again.
        """
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        result = await self._rename(renamer, ep, tags="ab:42, ab:renamed")

        assert result == []
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.add_tag.assert_not_awaited()

    async def test_tagging_failure_does_not_break_rename(self, renamer):
        """The notification is still returned when the tagging API raises — tagging must
        never affect the main flow.
        """
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        renamer.client.client.torrents_rename_file.return_value = True
        renamer.client.client.add_tag.side_effect = RuntimeError("qB down")
        result = await self._rename(renamer, ep, _hash="hash-tag-fail")

        assert len(result) == 1
        assert result[0].episode == 5

    async def test_failed_rename_does_not_tag(self, renamer):
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        renamer.client.client.torrents_rename_file.return_value = False
        result = await self._rename(renamer, ep, _hash="hash-fail-tag")

        assert result == []
        renamer.client.client.add_tag.assert_not_awaited()

    async def test_none_method_does_not_tag(self, renamer):
        """The none method does not rename and must not add the processed tag."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        await self._rename(renamer, ep, method="none")

        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.add_tag.assert_not_awaited()

    async def test_none_method_notifies_once_across_loops(self, renamer):
        """The none method sends the download-complete notification without renaming;
        the torrent is processed every round but notified once (#1082).
        """
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        first = await self._rename(renamer, ep, method="none", _hash="hash-none")
        second = await self._rename(renamer, ep, method="none", _hash="hash-none")

        assert first == [Notification(official_title="My Anime", season=1, episode=5)]
        assert second == []
        renamer.client.client.torrents_rename_file.assert_not_awaited()

    async def test_unchanged_path_notifies_once_for_configured_strategy(self, renamer):
        """Notify once on the first round when the file name is already the target
        (#1082).
        """
        ep = EpisodeFile(
            media_path="My Anime S01E05.mkv",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )
        loops = [
            await self._rename(
                renamer,
                ep,
                media_path="My Anime S01E05.mkv",
                _hash="hash-unchanged",
            )
            for _ in range(2)
        ]

        expected = [Notification(official_title="My Anime", season=1, episode=5)]
        assert loops == [expected, []]
        renamer.client.client.torrents_rename_file.assert_not_awaited()

    async def test_unchanged_path_fallback_round_defers_record_and_notification(
        self, renamer
    ):
        """When the selected strategy is unregistered and this round falls back to none,
        the original name is not final: create no operation record and do not notify; in
        the round after the strategy returns, notify once even if the name is unchanged
        (#1082).
        """
        from module.database import Database

        ep = EpisodeFile(
            media_path="My Anime S01E05.mkv",
            title="My Anime",
            season=1,
            episode=5,
            suffix=".mkv",
        )

        async def loop(method: str) -> list[Notification]:
            return await self._rename(
                renamer,
                ep,
                media_path="My Anime S01E05.mkv",
                method=method,
                _hash="hash-fallback",
            )

        async def operation() -> RenameOperation | None:
            async with Database() as db:
                return await db.rename_operation.get_by_target(
                    downloader_type=renamer._downloader_type(),
                    save_path=self.SAVE_PATH,
                    target_path="My Anime S01E05.mkv",
                    active_only=False,
                )

        assert await loop("not-installed") == []
        assert await operation() is None
        assert [await loop("pn") for _ in range(2)] == [
            [Notification(official_title="My Anime", season=1, episode=5)],
            [],
        ]
        row = await operation()
        assert row is not None and row.state == "done"
        renamer.client.client.torrents_rename_file.assert_not_awaited()

    async def test_unchanged_path_done_row_pruned_only_after_task_removed(
        self, renamer
    ):
        """After an unchanged-path done record expires, keep it while the task exists
        and do not notify again; clean it up once the task is deleted from the
        downloader so the table does not grow forever with deleted torrents (#1082).
        """
        from module.database import Database

        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        assert await self._rename(renamer, ep, method="none", _hash="hash-gone")
        async with Database() as db:
            row = await db.rename_operation.get_by_target(
                downloader_type=renamer._downloader_type(),
                save_path=self.SAVE_PATH,
                target_path="old.mkv",
                active_only=False,
            )
            assert row is not None
            row_id = row.id
            row.updated_at = datetime.now(UTC) - timedelta(days=31)
            db.session.add(row)
            await db.session.commit()

        assert await self._rename(renamer, ep, method="none", _hash="hash-gone") == []
        async with Database() as db:
            assert await db.rename_operation.get(row_id) is not None

        # only another task remains in the downloader: the original was deleted
        await self._rename(
            renamer, ep, media_path="other.mkv", method="none", _hash="hash-other"
        )
        async with Database() as db:
            assert await db.rename_operation.get(row_id) is None

    @pytest.mark.parametrize("remove_bad_torrent", [False, True])
    async def test_parse_fails(self, renamer, remove_bad_torrent):
        """No notification on parse failure; delete the torrent only when
        remove_bad_torrent=True.
        """
        result = await self._rename(
            renamer,
            None,
            media_path="bad.mkv",
            _hash="hash_bad",
            remove_bad_torrent=remove_bad_torrent,
        )

        assert result == []
        if remove_bad_torrent:
            renamer.client.client.torrents_delete.assert_called_once_with(
                "hash_bad", delete_files=True
            )
        else:
            renamer.client.client.torrents_delete.assert_not_called()


# ---------------------------------------------------------------------------
# rename_collection
# ---------------------------------------------------------------------------


class TestRenameCollection:
    @pytest.fixture
    def renamer(self, mock_qb_client):
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client
        return Renamer(client)

    async def test_renames_each_file(self, renamer):
        """rename_collection iterates media_list and renames each valid file."""
        media_list = ["ep01.mkv", "ep02.mkv", "ep03.mkv"]

        def mock_parser(torrent_path, season, **kwargs):
            ep_num = int(torrent_path.replace("ep", "").replace(".mkv", ""))
            return EpisodeFile(
                media_path=torrent_path,
                title="Anime",
                season=season,
                episode=ep_num,
                suffix=".mkv",
            )

        with patch.object(renamer._parser, "torrent_parser", side_effect=mock_parser):
            renamer.client.client.torrents_rename_file.return_value = True
            await renamer.rename_collection(
                media_list=media_list,
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash123",
            )

        assert renamer.client.client.torrents_rename_file.call_count == 3

    async def test_collection_success_adds_renamed_tag(self, renamer):
        """Tag the collection ab:renamed once all files are renamed (#147)."""
        media_list = ["ep01.mkv", "ep02.mkv"]

        def mock_parser(torrent_path, season, **kwargs):
            ep_num = int(torrent_path.replace("ep", "").replace(".mkv", ""))
            return EpisodeFile(
                media_path=torrent_path,
                title="Anime",
                season=season,
                episode=ep_num,
                suffix=".mkv",
            )

        with patch.object(renamer._parser, "torrent_parser", side_effect=mock_parser):
            renamer.client.client.torrents_rename_file.return_value = True
            await renamer.rename_collection(
                media_list=media_list,
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash123",
            )

        renamer.client.client.add_tag.assert_awaited_once_with("hash123", "ab:renamed")

    async def test_collection_parse_failure_does_not_tag(self, renamer):
        """Do not add the processed tag when a media file fails to parse (and will not
        be renamed).
        """
        media_list = ["ep01.mkv", "garbage-name.mkv"]

        def mock_parser(torrent_path, season, **kwargs):
            if "garbage" in torrent_path:
                return None
            return EpisodeFile(
                media_path=torrent_path,
                title="Anime",
                season=season,
                episode=1,
                suffix=".mkv",
            )

        with patch.object(renamer._parser, "torrent_parser", side_effect=mock_parser):
            renamer.client.client.torrents_rename_file.return_value = True
            await renamer.rename_collection(
                media_list=media_list,
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash-parse-fail",
            )

        renamer.client.client.add_tag.assert_not_awaited()

    async def test_collection_failure_does_not_tag(self, renamer):
        ep = EpisodeFile(
            media_path="ep01.mkv", title="Anime", season=1, episode=1, suffix=".mkv"
        )
        with patch.object(renamer._parser, "torrent_parser", return_value=ep):
            renamer.client.client.torrents_rename_file.return_value = False
            await renamer.rename_collection(
                media_list=["ep01.mkv"],
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash-collection-fail",
            )

        renamer.client.client.add_tag.assert_not_awaited()

    async def test_skips_deep_files(self, renamer):
        """Files deeper than 2 levels are skipped (not is_ep)."""
        media_list = ["ep01.mkv", "extras/bonus/ep_sp.mkv"]

        ep = EpisodeFile(
            media_path="ep01.mkv",
            title="Anime",
            season=1,
            episode=1,
            suffix=".mkv",
        )
        with patch.object(renamer._parser, "torrent_parser", return_value=ep):
            renamer.client.client.torrents_rename_file.return_value = True
            await renamer.rename_collection(
                media_list=media_list,
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash123",
            )

        # Only called once for ep01.mkv (depth 1)
        assert renamer.client.client.torrents_rename_file.call_count == 1

    @staticmethod
    def _rename_new_paths(mock_client) -> list[str]:
        """Extract the new_path argument of each torrents_rename_file call."""
        return [
            call.kwargs["new_path"]
            for call in mock_client.torrents_rename_file.call_args_list
        ]

    async def test_rename_collection_movie_multifile_targets_distinct(self, renamer):
        """Multi-file movie torrents (feature + extras) must not all produce the same
        target name: the main file gets the clean name, the rest append the original
        file stem to stay distinct.
        """
        media_list = ["Tenki no Ko.mkv", "Tenki no Ko Extra PV.mkv"]
        renamer.client.client.torrents_rename_file.return_value = True
        await renamer.rename_collection(
            media_list=media_list,
            bangumi_name="天气之子 (2019)",
            season=1,
            method="advance",
            _hash="hash_movie",
            episode_type="movie",
            file_sizes={
                "Tenki no Ko.mkv": 8_000_000_000,
                "Tenki no Ko Extra PV.mkv": 100_000_000,
            },
        )

        new_paths = self._rename_new_paths(renamer.client.client)
        assert len(new_paths) == 2
        assert len(set(new_paths)) == 2
        assert "天气之子 (2019).mkv" in new_paths

    async def test_rename_collection_movie_largest_file_gets_clean_name(self, renamer):
        """The largest file is the main file even when it is not first in the list."""
        media_list = ["Extras Menu.mkv", "Tenki no Ko Main Feature.mkv"]
        renamer.client.client.torrents_rename_file.return_value = True
        await renamer.rename_collection(
            media_list=media_list,
            bangumi_name="天气之子 (2019)",
            season=1,
            method="advance",
            _hash="hash_movie",
            episode_type="movie",
            file_sizes={
                "Extras Menu.mkv": 100_000_000,
                "Tenki no Ko Main Feature.mkv": 8_000_000_000,
            },
        )

        calls = renamer.client.client.torrents_rename_file.call_args_list
        by_old = {c.kwargs["old_path"]: c.kwargs["new_path"] for c in calls}
        assert by_old["Tenki no Ko Main Feature.mkv"] == "天气之子 (2019).mkv"
        assert by_old["Extras Menu.mkv"] == "天气之子 (2019) - Extras Menu.mkv"

    async def test_rename_collection_movie_already_renamed_skips_rename(self, renamer):
        """Distinct names are idempotent: an already renamed multi-file movie torrent
        does not trigger renaming again next round.
        """
        media_list = [
            "天气之子 (2019).mkv",
            "天气之子 (2019) - Tenki no Ko Extra PV.mkv",
        ]
        renamer.client.client.torrents_rename_file.return_value = True
        await renamer.rename_collection(
            media_list=media_list,
            bangumi_name="天气之子 (2019)",
            season=1,
            method="advance",
            _hash="hash_movie",
            episode_type="movie",
            file_sizes={
                "天气之子 (2019).mkv": 8_000_000_000,
                "天气之子 (2019) - Tenki no Ko Extra PV.mkv": 100_000_000,
            },
        )

        renamer.client.client.torrents_rename_file.assert_not_called()


# ---------------------------------------------------------------------------
# rename_subtitles
# ---------------------------------------------------------------------------


class TestRenameSubtitles:
    @pytest.fixture
    def renamer(self, mock_qb_client):
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client
        return Renamer(client)

    async def test_renames_subtitles_with_language(self, renamer):
        """rename_subtitles prepends subtitle_ to method and renames files."""
        sub = SubtitleFile(
            media_path="sub.ass",
            title="Anime",
            season=1,
            episode=1,
            language="zh",
            suffix=".ass",
        )
        with patch.object(renamer._parser, "torrent_parser", return_value=sub):
            renamer.client.client.torrents_rename_file.return_value = True
            await renamer.rename_subtitles(
                subtitle_list=["sub.ass"],
                torrent_name="[Sub] Anime - 01.mkv",
                bangumi_name="Anime",
                season=1,
                method="pn",
                _hash="hash123",
            )

        renamer.client.client.torrents_rename_file.assert_called_once()
        call_args = renamer.client.client.torrents_rename_file.call_args
        new_path = (
            call_args[1]["new_path"]
            if "new_path" in (call_args[1] or {})
            else call_args[0][2]
        )
        assert ".zh." in new_path


# ---------------------------------------------------------------------------
# rename (full flow)
# ---------------------------------------------------------------------------


class TestRenameFlow:
    @pytest.fixture
    def renamer(self, mock_qb_client):
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client
        return Renamer(client)

    async def test_single_file_rename(self, renamer):
        """Full rename flow for a single-file torrent."""
        renamer.client.client.torrents_info.return_value = [
            {
                "hash": "h1",
                "name": "[Sub] Anime - 01.mkv",
                "save_path": "/downloads/Bangumi/Anime (2024)/Season 1",
            }
        ]
        renamer.client.client.torrents_files.return_value = [
            {"name": "[Sub] Anime - 01.mkv"}
        ]
        renamer.client.client.torrents_rename_file.return_value = True

        ep = EpisodeFile(
            media_path="[Sub] Anime - 01.mkv",
            title="Anime",
            season=1,
            episode=1,
            suffix=".mkv",
        )
        with (
            patch.object(renamer._parser, "torrent_parser", return_value=ep),
            patch("module.manager.renamer.settings") as mock_settings,
        ):
            mock_settings.plugins.slots.rename_strategy = "pn"
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch("module.downloader.path.settings") as mock_path_settings:
                mock_path_settings.downloader.path = "/downloads/Bangumi"
                result = await renamer.rename()

        assert len(result) == 1
        assert result[0].episode == 1

    async def test_collection_sets_category(self, renamer):
        """Multi-file torrent triggers collection rename and set_category."""
        renamer.client.client.torrents_info.return_value = [
            {
                "hash": "h1",
                "name": "Anime Collection",
                "save_path": "/downloads/Bangumi/Anime (2024)/Season 1",
            }
        ]
        renamer.client.client.torrents_files.return_value = [
            {"name": "ep01.mkv"},
            {"name": "ep02.mkv"},
            {"name": "ep03.mkv"},
        ]
        renamer.client.client.torrents_rename_file.return_value = True

        def mock_parser(torrent_path, season, **kwargs):
            ep_num = int(torrent_path.replace("ep", "").replace(".mkv", ""))
            return EpisodeFile(
                media_path=torrent_path,
                title="Anime",
                season=season,
                episode=ep_num,
                suffix=".mkv",
            )

        with (
            patch.object(renamer._parser, "torrent_parser", side_effect=mock_parser),
            patch("module.manager.renamer.settings") as mock_settings,
        ):
            mock_settings.plugins.slots.rename_strategy = "pn"
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch("module.downloader.path.settings") as mock_path_settings:
                mock_path_settings.downloader.path = "/downloads/Bangumi"
                await renamer.rename()

        renamer.client.client.set_category.assert_called_once_with(
            "h1", "BangumiCollection"
        )

    async def test_rename_flow_movie_collection_uses_file_sizes(self, renamer):
        """A multi-file movie torrent through the full rename flow picks the main file
        by size, with distinct target names.
        """
        renamer.client.client.torrents_info.return_value = [
            {
                "hash": "h1",
                "name": "天气之子 Movie BDRip",
                "save_path": "/downloads/Bangumi/天气之子 (2019)",
            }
        ]
        renamer.client.client.torrents_files.return_value = [
            {"name": "Menu PV.mkv", "size": 100_000_000},
            {"name": "Tenki no Ko.mkv", "size": 8_000_000_000},
        ]
        renamer.client.client.torrents_rename_file.return_value = True

        with (
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value={"h1": (0, "movie")}),
            ),
            patch("module.manager.renamer.settings") as mock_settings,
        ):
            mock_settings.plugins.slots.rename_strategy = "advance"
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch("module.downloader.path.settings") as mock_path_settings:
                mock_path_settings.downloader.path = "/downloads/Bangumi"
                await renamer.rename()

        calls = renamer.client.client.torrents_rename_file.call_args_list
        by_old = {c.kwargs["old_path"]: c.kwargs["new_path"] for c in calls}
        assert by_old["Tenki no Ko.mkv"] == "天气之子 (2019).mkv"
        assert by_old["Menu PV.mkv"] == "天气之子 (2019) - Menu PV.mkv"

    async def test_no_media_files_no_crash(self, renamer):
        """When torrent has no media files, logs warning but doesn't crash."""
        renamer.client.client.torrents_info.return_value = [
            {
                "hash": "h1",
                "name": "No Media",
                "save_path": "/downloads/Bangumi/Anime/Season 1",
            }
        ]
        renamer.client.client.torrents_files.return_value = [
            {"name": "readme.txt"},
            {"name": "info.nfo"},
        ]
        with patch("module.manager.renamer.settings") as mock_settings:
            mock_settings.plugins.slots.rename_strategy = "pn"
            with patch("module.downloader.path.settings") as mock_path_settings:
                mock_path_settings.downloader.path = "/downloads/Bangumi"
                result = await renamer.rename()

        assert result == []
        renamer.client.client.torrents_rename_file.assert_not_called()


class TestRevisionConflictFlow:
    V1 = "[ANi] 尼古喵喵 - 01 [1080P][Baha][WEB-DL][AAC AVC][CHT].mp4"
    V2 = "[ANi] 尼古喵喵 - 01 [V2][1080P][Baha][WEB-DL][AAC AVC][CHT].mp4"
    TARGET = "尼古喵喵 S01E01.mp4"
    SAVE_PATH = "/downloads/Bangumi/尼古喵喵 (2026)/Season 1"

    @pytest.fixture
    def renamer(self, mock_qb_client):
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            mock_settings.bangumi_manage.remove_bad_torrent = False
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client

        async def torrent_exists(torrent_hash):
            infos = mock_qb_client.torrents_info.return_value
            return isinstance(infos, list) and any(
                item.get("hash") == torrent_hash for item in infos
            )

        mock_qb_client.torrent_exists.side_effect = torrent_exists
        return Renamer(client)

    def _infos(self):
        return [
            {
                "hash": "old-v1",
                "name": self.V1,
                "save_path": self.SAVE_PATH,
                "tags": "ab:42, ab:renamed",
            },
            {
                "hash": "new-v2",
                "name": self.V2,
                "save_path": self.SAVE_PATH,
                "tags": "ab:42",
            },
        ]

    @staticmethod
    def _offsets():
        return {"new-v2": (0, "episode")}

    async def test_renamed_tag_skips_before_file_and_offset_queries(
        self, renamer, monkeypatch
    ):
        from module.manager import renamer as renamer_module

        # this process already published its torrent.organized (otherwise it republishes
        # once by current file name)
        monkeypatch.setitem(renamer_module._organized_published, "old-v1", ())
        renamer.client.client.torrents_info.return_value = [self._infos()[0]]
        with patch.object(renamer, "_batch_lookup_offsets", AsyncMock()) as lookup:
            assert await renamer.rename() == []

        renamer.client.client.torrents_files.assert_not_awaited()
        lookup.assert_not_awaited()

    async def test_overlapping_ordinary_rename_is_claimed_once(
        self, renamer, test_settings
    ):
        import asyncio

        info = self._infos()[1]
        renamer.client.client.torrents_info.return_value = [info]
        renamer.client.client.torrents_files.return_value = [{"name": self.V2}]
        renamer.client.client.torrents_rename_file.return_value = RenameResult(
            RenameOutcome.RENAMED
        )
        test_settings.plugins.slots.rename_strategy = "pn"
        other = Renamer(renamer.client)

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
            patch.object(
                other,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            results = await asyncio.gather(renamer.rename(), other.rename())

        assert sum(len(result) for result in results) == 1
        renamer.client.client.torrents_rename_file.assert_awaited_once()

        from module.database import Database

        async with Database() as db:
            operation = await db.rename_operation.get_by_target(
                downloader_type=renamer._downloader_type(),
                save_path=self.SAVE_PATH,
                target_path=self.TARGET,
                active_only=False,
            )
        assert operation is not None
        assert operation.state == "done"
        assert operation.attempt_count == 1

    async def test_ordinary_rename_reconciles_downloader_success_after_crash(
        self, renamer
    ):
        info = self._infos()[1]
        # qB already exposes the canonical name, but the durable operation row
        # was not marked done before the previous process stopped.
        renamer.client.client.torrents_files.return_value = [{"name": self.TARGET}]
        prepared = PreparedMediaRename(
            episode=EpisodeFile(
                media_path=self.V2,
                title="尼古喵喵",
                season=1,
                episode=1,
                suffix=".mp4",
            ),
            source_path=self.V2,
            target_path=self.TARGET,
        )

        report = await renamer._run_ordinary_rename(
            info=info,
            prepared=prepared,
            identity=None,
            bangumi_name="尼古喵喵",
            episode_offset=0,
        )

        assert report.result.outcome is RenameOutcome.ALREADY_APPLIED
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        from module.database import Database

        async with Database() as db:
            operation = await db.rename_operation.get_by_target(
                downloader_type=renamer._downloader_type(),
                save_path=self.SAVE_PATH,
                target_path=self.TARGET,
                active_only=False,
            )
        assert operation is not None
        assert operation.state == "done"

    async def test_hold_conflict_is_persistent_and_notified_once(
        self, renamer, test_settings
    ):
        renamer.client.client.torrents_info.return_value = self._infos()

        async def files(torrent_hash):
            if torrent_hash == "old-v1":
                return [{"name": self.TARGET}]
            return [{"name": self.V2}]

        renamer.client.client.torrents_files.side_effect = files
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "hold"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert len(renamer.events) == 1
        renamer.client.client.torrents_rename_file.assert_not_awaited()

        restarted = Renamer(renamer.client)
        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                restarted,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await restarted.rename() == []

        assert restarted.events == []
        renamer.client.client.torrents_rename_file.assert_not_awaited()

    @pytest.mark.parametrize(
        "decide",
        [
            lambda request: 1 / 0,
            lambda request: "replace",  # not a ConflictDecision
        ],
    )
    async def test_plugin_conflict_policy_failure_holds_instead_of_aborting(
        self, renamer, test_settings, decide
    ):
        from types import SimpleNamespace

        from ab_sdk import points
        from module.plugin import host
        from module.plugin.registry import ProviderEntry

        impl = SimpleNamespace(decide=decide)
        host.get_registry().add_provider(
            points.CONFLICT_POLICY, ProviderEntry("ext", "ext-policy", lambda: impl)
        )
        renamer.client.client.torrents_info.return_value = self._infos()

        async def files(torrent_hash):
            if torrent_hash == "old-v1":
                return [{"name": self.TARGET}]
            return [{"name": self.V2}]

        renamer.client.client.torrents_files.side_effect = files
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "ext-policy"

        try:
            with (
                patch("module.manager.renamer.settings", test_settings),
                patch.object(
                    renamer,
                    "_batch_lookup_offsets",
                    AsyncMock(return_value=self._offsets()),
                ),
            ):
                assert await renamer.rename() == []
        finally:
            host.get_registry().remove_plugin("ext")

        # a plugin failure is treated as hold: record the conflict and notify, keep the
        # old version
        assert len(renamer.events) == 1
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.torrents_delete.assert_not_awaited()

    async def test_replace_stages_promotes_then_deletes_old(
        self, renamer, test_settings
    ):
        infos = self._infos()
        renamer.client.client.torrents_info.return_value = infos
        paths = {"old-v1": self.TARGET, "new-v2": self.V2}

        async def files(torrent_hash):
            return [{"name": paths[torrent_hash]}]

        async def rename(torrent_hash, old_path, new_path, verify=True):
            assert paths[torrent_hash] == old_path
            paths[torrent_hash] = new_path
            return RenameResult(RenameOutcome.RENAMED)

        async def delete(torrent_hash, delete_files=True):
            infos[:] = [info for info in infos if info["hash"] != torrent_hash]
            return True

        renamer.client.client.torrents_files.side_effect = files
        renamer.client.client.torrents_rename_file.side_effect = rename
        renamer.client.client.torrents_delete.side_effect = delete
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            result = await renamer.rename()

        assert len(result) == 1
        assert paths["new-v2"] == self.TARGET
        assert ".ab-replaced-v1-old-v1" in paths["old-v1"]
        renamer.client.client.torrents_delete.assert_awaited_once_with(
            "old-v1", delete_files=True
        )
        assert renamer.events == []

    async def test_promotion_failure_restores_v1_and_waits_for_retry(
        self, renamer, test_settings
    ):
        renamer.client.client.torrents_info.return_value = self._infos()
        paths = {"old-v1": self.TARGET, "new-v2": self.V2}

        async def files(torrent_hash):
            return [{"name": paths[torrent_hash]}]

        async def rename(torrent_hash, old_path, new_path, verify=True):
            if torrent_hash == "new-v2":
                return RenameResult(
                    RenameOutcome.RETRYABLE_FAILURE, detail="qB unavailable"
                )
            assert paths[torrent_hash] == old_path
            paths[torrent_hash] = new_path
            return RenameResult(RenameOutcome.RENAMED)

        renamer.client.client.torrents_files.side_effect = files
        renamer.client.client.torrents_rename_file.side_effect = rename
        renamer.client.client.torrents_delete.return_value = True
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert paths["old-v1"] == self.TARGET
        assert paths["new-v2"] == self.V2
        assert renamer.client.client.torrents_rename_file.await_count == 3
        renamer.client.client.torrents_delete.assert_not_awaited()

        restarted = Renamer(renamer.client)
        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                restarted,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await restarted.rename() == []
        assert renamer.client.client.torrents_rename_file.await_count == 3

    async def test_multifile_candidate_falls_back_to_hold(self, renamer, test_settings):
        renamer.client.client.torrents_info.return_value = self._infos()

        async def files(torrent_hash):
            if torrent_hash == "old-v1":
                return [{"name": self.TARGET}]
            return [{"name": self.V2}, {"name": "尼古喵喵 - 01.ass"}]

        renamer.client.client.torrents_files.side_effect = files
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert len(renamer.events) == 1
        assert "single-file" in renamer.events[0].reason
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.torrents_delete.assert_not_awaited()

    async def test_missing_v2_after_staging_restores_v1_before_conflict(
        self, renamer, test_settings
    ):
        renamer.client.client.torrents_info.return_value = self._infos()
        paths = {"old-v1": self.TARGET, "new-v2": self.V2}
        new_queries = 0

        async def files(torrent_hash):
            nonlocal new_queries
            if torrent_hash == "new-v2":
                new_queries += 1
                if new_queries > 1:
                    return []
            return [{"name": paths[torrent_hash]}]

        async def rename(torrent_hash, old_path, new_path, verify=True):
            assert paths[torrent_hash] == old_path
            paths[torrent_hash] = new_path
            return RenameResult(RenameOutcome.RENAMED)

        renamer.client.client.torrents_files.side_effect = files
        renamer.client.client.torrents_rename_file.side_effect = rename
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert paths["old-v1"] == self.TARGET
        assert len(renamer.events) == 1
        assert "V1 was restored" in renamer.events[0].reason
        renamer.client.client.torrents_delete.assert_not_awaited()

    async def test_multifile_owner_blocks_destructive_replacement(
        self, renamer, test_settings
    ):
        renamer.client.client.torrents_info.return_value = self._infos()

        async def files(torrent_hash):
            if torrent_hash == "old-v1":
                return [{"name": self.TARGET}, {"name": "old-release.nfo"}]
            return [{"name": self.V2}]

        renamer.client.client.torrents_files.side_effect = files
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert len(renamer.events) == 1
        assert "single-file" in renamer.events[0].reason
        renamer.client.client.torrents_rename_file.assert_not_awaited()
        renamer.client.client.torrents_delete.assert_not_awaited()

    async def test_multi_episode_collection_conflicts_are_persistent(
        self, renamer, test_settings
    ):
        info = {
            "hash": "season-pack",
            "name": "[ANi] 尼古喵喵 01-02 [1080P].torrent",
            "save_path": self.SAVE_PATH,
            "tags": "ab:42",
        }
        renamer.client.client.torrents_info.return_value = [info]
        renamer.client.client.torrents_files.return_value = [
            {"name": "raw01.mp4"},
            {"name": "raw02.mp4"},
        ]
        renamer.client.client.torrents_rename_file.return_value = RenameResult(
            RenameOutcome.DESTINATION_EXISTS, detail="target exists"
        )
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.bangumi_manage.remove_bad_torrent = True
        test_settings.plugins.slots.conflict_policy = "replace"

        def parse(torrent_path, **kwargs):
            episode = 1 if "01" in torrent_path else 2
            return EpisodeFile(
                media_path=torrent_path,
                title="尼古喵喵",
                season=1,
                episode=episode,
                suffix=".mp4",
            )

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(renamer._parser, "torrent_parser", side_effect=parse),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value={"season-pack": (0, "episode")}),
            ),
        ):
            assert await renamer.rename() == []

        assert renamer.client.client.torrents_rename_file.await_count == 2
        assert len(renamer.events) == 2
        renamer.client.client.torrents_delete.assert_not_awaited()
        renamer.client.client.set_category.assert_not_awaited()

        restarted = Renamer(renamer.client)
        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(restarted._parser, "torrent_parser", side_effect=parse),
            patch.object(
                restarted,
                "_batch_lookup_offsets",
                AsyncMock(return_value={"season-pack": (0, "episode")}),
            ),
        ):
            assert await restarted.rename() == []

        assert renamer.client.client.torrents_rename_file.await_count == 2
        assert restarted.events == []

    async def test_restart_finishes_forward_cleanup_after_promotion(
        self, renamer, test_settings
    ):
        infos = self._infos()
        renamer.client.client.torrents_info.return_value = infos
        paths = {"old-v1": self.TARGET, "new-v2": self.V2}

        async def files(torrent_hash):
            return [{"name": paths[torrent_hash]}]

        async def rename(torrent_hash, old_path, new_path, verify=True):
            assert paths[torrent_hash] == old_path
            paths[torrent_hash] = new_path
            return RenameResult(RenameOutcome.RENAMED)

        renamer.client.client.torrents_files.side_effect = files
        renamer.client.client.torrents_rename_file.side_effect = rename
        renamer.client.client.torrents_delete.return_value = False
        test_settings.plugins.slots.rename_strategy = "pn"
        test_settings.plugins.slots.conflict_policy = "replace"

        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                renamer,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            assert await renamer.rename() == []

        assert paths["new-v2"] == self.TARGET
        assert ".ab-replaced-v1-old-v1" in paths["old-v1"]

        from datetime import datetime, timedelta

        from module.database import Database

        async with Database() as db:
            operation = await db.rename_operation.get_by_target(
                downloader_type=renamer._downloader_type(),
                save_path=self.SAVE_PATH,
                target_path=self.TARGET,
            )
            assert operation is not None
            assert operation.state == "new_promoted"
            await db.rename_operation.set_state(
                operation.id,
                "new_promoted",
                retry_at=datetime.now(UTC) - timedelta(seconds=1),
            )

        async def delete(torrent_hash, delete_files=True):
            infos[:] = [info for info in infos if info["hash"] != torrent_hash]
            return True

        renamer.client.client.torrents_delete.side_effect = delete
        restarted = Renamer(renamer.client)
        with (
            patch("module.manager.renamer.settings", test_settings),
            patch.object(
                restarted,
                "_batch_lookup_offsets",
                AsyncMock(return_value=self._offsets()),
            ),
        ):
            result = await restarted.rename()

        assert len(result) == 1
        assert paths["new-v2"] == self.TARGET
        assert renamer.client.client.torrents_delete.await_count == 2


# ---------------------------------------------------------------------------
# _parse_bangumi_id_from_tags
# ---------------------------------------------------------------------------


class TestParseBangumiIdFromTags:
    """Tests for Renamer._parse_bangumi_id_from_tags static method."""

    def test_single_ab_tag(self):
        """Parses 'ab:123' format correctly."""
        result = Renamer._parse_bangumi_id_from_tags("ab:123")
        assert result == 123

    def test_ab_tag_with_other_tags(self):
        """Extracts ab tag from comma-separated list."""
        result = Renamer._parse_bangumi_id_from_tags("anime,ab:456,downloaded")
        assert result == 456

    def test_ab_tag_with_spaces(self):
        """Handles whitespace around tags."""
        result = Renamer._parse_bangumi_id_from_tags("  ab:789 , other_tag ")
        assert result == 789

    def test_empty_string(self):
        """Returns None for empty string."""
        result = Renamer._parse_bangumi_id_from_tags("")
        assert result is None

    def test_none_input(self):
        """Returns None for None input."""
        result = Renamer._parse_bangumi_id_from_tags(None)
        assert result is None

    def test_no_ab_tag(self):
        """Returns None when no ab: tag present."""
        result = Renamer._parse_bangumi_id_from_tags("anime,downloaded,HD")
        assert result is None

    def test_invalid_ab_tag_non_numeric(self):
        """Returns None when ab: tag has non-numeric value."""
        result = Renamer._parse_bangumi_id_from_tags("ab:not_a_number")
        assert result is None

    def test_ab_tag_first_match(self):
        """Returns first ab: tag if multiple present."""
        result = Renamer._parse_bangumi_id_from_tags("ab:111,ab:222")
        assert result == 111

    def test_ab_tag_zero(self):
        """Handles ab:0 correctly."""
        result = Renamer._parse_bangumi_id_from_tags("ab:0")
        assert result == 0

    def test_ab_tag_large_number(self):
        """Handles large bangumi IDs."""
        result = Renamer._parse_bangumi_id_from_tags("ab:999999")
        assert result == 999999


# ---------------------------------------------------------------------------
# gen_path with offsets
# ---------------------------------------------------------------------------


class TestGenPathWithOffsets:
    """Tests for gen_path with episode offsets; season offsets live in the folder."""

    def test_episode_offset_positive(self):
        """Episode offset adds to episode number."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=12)
        assert "E17" in result  # 5 + 12 = 17

    def test_episode_offset_negative(self):
        """Negative episode offset subtracts from episode number."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=15, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=-12)
        assert "E03" in result  # 15 - 12 = 3

    def test_episode_offset_negative_below_zero_ignored(self):
        """Negative offset that would go below 0 is ignored."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=5, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=-10)
        assert "E05" in result  # Would be -5, so offset ignored

    def test_episode_offset_producing_zero_ignored(self):
        """Offset that would make a positive episode become 0 is ignored (off-by-one guard)."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=12, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=-12)
        assert "E12" in result  # Would be 0, so offset ignored

    def test_episode_zero_preserved_without_offset(self):
        """Episode 0 (specials/OVAs) is preserved when no offset is applied."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=0, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=0)
        assert "E00" in result  # Episode 0 is valid for specials

    @pytest.mark.parametrize("season", [1, 2])
    def test_season_from_folder_used_directly(self, season):
        """The season offset applies to the folder only (already counted by
        gen_save_path); gen_path uses the season parsed from the folder without adding
        the offset again.
        """
        ep = EpisodeFile(
            media_path="old.mkv",
            title="My Anime",
            season=season,
            episode=5,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn")
        assert f"S0{season}E05" in result

    def test_both_offsets_combined(self):
        """Episode offset applied to filename, season offset applied to folder path.

        The folder path already includes season_offset (Season 2 in this case).
        Only episode_offset is applied during filename generation.
        """
        # Simulate file in Season 2 folder (season_offset=1 applied to folder: 1+1=2)
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=2, episode=13, suffix=".mkv"
        )
        result = Renamer.gen_path(ep, "Bangumi", method="pn", episode_offset=-12)
        assert "S02E01" in result  # Season 2 from folder, Episode 13-12=1

    def test_offset_with_advance_method(self):
        """Offset works with advance rename method."""
        ep = EpisodeFile(
            media_path="old.mkv", title="My Anime", season=1, episode=25, suffix=".mkv"
        )
        result = Renamer.gen_path(
            ep, "Bangumi Name", method="advance", episode_offset=-12
        )
        assert result == "Bangumi Name S01E13.mkv"

    def test_offset_with_subtitle_method(self):
        """Offset works with subtitle rename methods."""
        sub = SubtitleFile(
            media_path="sub.ass",
            title="My Anime",
            season=1,
            episode=25,
            language="zh",
            suffix=".ass",
        )
        result = Renamer.gen_path(sub, "Bangumi", method="pn", episode_offset=-12)
        assert "E13" in result  # 25 - 12 = 13

    def test_offset_none_method_unchanged(self):
        """None method returns original path regardless of offset."""
        ep = EpisodeFile(
            media_path="original/path/file.mkv",
            title="Test",
            season=1,
            episode=1,
            suffix=".mkv",
        )
        result = Renamer.gen_path(ep, "Bangumi", method="none", episode_offset=100)
        assert result == "original/path/file.mkv"


# ---------------------------------------------------------------------------
# _batch_lookup_offsets
# ---------------------------------------------------------------------------


async def _lookup_one(renamer, *, torrent_hash, torrent_name, save_path, tags):
    info = {
        "hash": torrent_hash,
        "name": torrent_name,
        "save_path": save_path,
        "tags": tags,
    }
    return (await renamer._batch_lookup_offsets([info])).get(torrent_hash)


class TestLookupOffsets:
    """Renamer._batch_lookup_offsets: link bangumi by qb_hash → tag → torrent name →
    save path.
    """

    @pytest.fixture
    def renamer(self, mock_qb_client):
        """Create Renamer with mocked internals."""
        with patch("module.downloader.download_client.settings") as mock_settings:
            mock_settings.downloader.type = "qbittorrent"
            mock_settings.downloader.host = "localhost:8080"
            mock_settings.downloader.username = "admin"
            mock_settings.downloader.password = "admin"
            mock_settings.downloader.ssl = False
            mock_settings.downloader.path = "/downloads/Bangumi"
            mock_settings.bangumi_manage.group_tag = False
            with patch(
                "module.downloader.download_client.DownloadClient._DownloadClient__getClient",
                return_value=mock_qb_client,
            ):
                client = DownloadClient()
        client.client = mock_qb_client
        return Renamer(client)

    async def test_lookup_by_qb_hash(self, renamer, db_session):
        """First priority: lookup by qb_hash in Torrent table."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi, Torrent

        # Create bangumi with offsets
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Test Anime",
            year="2024",
            title_raw="test_raw",
            season=1,
            episode_offset=-12,
            season_offset=1,
        )
        await bangumi_db.add(bangumi)

        # Create torrent linked to bangumi
        torrent_db = TorrentDatabase(db_session)
        torrent = Torrent(
            name="Test Torrent",
            url="https://example.com/torrent",
            refer_id=bangumi.id,
            qb_hash="abc123hash",
        )
        await torrent_db.add(torrent)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="abc123hash",
                torrent_name="irrelevant",
                save_path="/irrelevant/path",
                tags="",
            )

        assert episode_offset == -12

    async def test_lookup_by_tag_when_hash_not_found(self, renamer, db_session):
        """Second priority: lookup by ab:ID tag when qb_hash not found."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create bangumi with offsets
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Tagged Anime",
            year="2024",
            title_raw="tagged_raw",
            season=1,
            episode_offset=5,
            season_offset=0,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent_hash",
                torrent_name="irrelevant",
                save_path="/irrelevant/path",
                tags=f"ab:{bangumi.id}",
            )

        assert episode_offset == 5

    async def test_lookup_by_torrent_name(self, renamer, db_session):
        """Third priority: lookup by torrent name matching title_raw."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create bangumi with offsets
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Name Match Anime",
            year="2024",
            title_raw="[SubGroup] Name Match",
            season=1,
            episode_offset=-6,
            season_offset=2,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent_hash",
                torrent_name="[SubGroup] Name Match - 01 [1080p].mkv",
                save_path="/irrelevant/path",
                tags="",
            )

        assert episode_offset == -6

    async def test_lookup_by_save_path_fallback(self, renamer, db_session):
        """Fourth priority: lookup by save_path when other methods fail."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create bangumi with offsets and save_path
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Path Match Anime",
            year="2024",
            title_raw="unique_raw_that_wont_match",
            season=1,
            save_path="/downloads/Bangumi/Path Match Anime (2024)/Season 1",
            episode_offset=10,
            season_offset=-1,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent_hash",
                torrent_name="completely_different_name.mkv",
                save_path="/downloads/Bangumi/Path Match Anime (2024)/Season 1",
                tags="",
            )

        assert episode_offset == 10

    async def test_lookup_returns_zero_when_not_found(self, renamer, db_session):
        """No matching bangumi: offset 0."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent",
                torrent_name="no_match",
                save_path="/no/match/path",
                tags="",
            )

        assert episode_offset == 0

    async def test_lookup_skips_deleted_bangumi(self, renamer, db_session):
        """Skips deleted bangumi even if hash/tag matches."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create deleted bangumi
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Deleted Anime",
            year="2024",
            title_raw="deleted_raw",
            season=1,
            episode_offset=99,
            season_offset=99,
            deleted=True,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent",
                torrent_name="no_match",
                save_path="/no/match",
                tags=f"ab:{bangumi.id}",
            )

        # the bangumi is deleted: do not use its offset
        assert episode_offset == 0

    async def test_lookup_handles_database_exception(self, renamer):
        """No offset on a database exception: rename() skips the torrent this round
        instead of guessing 0.
        """
        with patch("module.manager.renamer.Database") as MockDatabase:
            MockDatabase.side_effect = Exception("Database connection failed")

            link = await _lookup_one(
                renamer,
                torrent_hash="any",
                torrent_name="any",
                save_path="/any",
                tags="",
            )

        assert link is None

    async def test_lookup_by_save_path_with_trailing_slash(self, renamer, db_session):
        """Save path matching works with trailing slashes."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create bangumi with save_path WITHOUT trailing slash
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Trailing Slash Test",
            year="2024",
            title_raw="unique_raw_trailing",
            season=1,
            save_path="/downloads/Bangumi/Test (2024)/Season 1",
            episode_offset=5,
            season_offset=2,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            # Query WITH trailing slash - should still match
            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent",
                torrent_name="no_match",
                save_path="/downloads/Bangumi/Test (2024)/Season 1/",
                tags="",
            )

        assert episode_offset == 5

    async def test_lookup_by_save_path_with_backslashes(self, renamer, db_session):
        """Save path matching works with Windows-style backslashes."""
        from module.database.bangumi import BangumiDatabase
        from module.database.torrent import TorrentDatabase
        from module.models import Bangumi

        # Create bangumi with forward slashes
        bangumi_db = BangumiDatabase(db_session)
        bangumi = Bangumi(
            official_title="Backslash Test",
            year="2024",
            title_raw="unique_raw_backslash",
            season=1,
            save_path="/downloads/Bangumi/Test (2024)/Season 1",
            episode_offset=3,
            season_offset=1,
        )
        await bangumi_db.add(bangumi)

        with patch("module.manager.renamer.Database") as MockDatabase:
            mock_db = MagicMock()
            mock_db.__aenter__ = AsyncMock(return_value=mock_db)
            mock_db.__aexit__ = AsyncMock(return_value=False)
            mock_db.torrent = TorrentDatabase(db_session)
            mock_db.bangumi = BangumiDatabase(db_session)
            MockDatabase.return_value = mock_db

            # Query with backslashes - should still match after normalization
            episode_offset, _ = await _lookup_one(
                renamer,
                torrent_hash="nonexistent",
                torrent_name="no_match",
                save_path="\\downloads\\Bangumi\\Test (2024)\\Season 1",
                tags="",
            )

        assert episode_offset == 3
