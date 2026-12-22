"""Local JSON workspace storage under tmp/projects/<project_id>/."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from dubpack.config import AppSettings
from dubpack.exceptions import ProjectNotFoundError
from dubpack.models import Project, ProjectSummary, utc_now_iso


class ProjectStore:
    """Manages persisted project workspaces inside tmp/projects/."""

    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings

    @property
    def root(self) -> Path:
        return self._settings.projects_dir

    def project_dir(self, project_id: str) -> Path:
        return self.root / project_id

    def project_json_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "project.json"

    def cache_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "cache"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def frames_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "frames"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def imported_clips_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "imported_clips"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def preview_clips_dir(self, project_id: str) -> Path:
        path = self.project_dir(project_id) / "preview_clips"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def raw_video_path(self, project_id: str) -> Path | None:
        proj_dir = self.project_dir(project_id)
        for candidate in proj_dir.glob("raw_source.*"):
            if candidate.is_file():
                return candidate
        return None

    def trimmed_video_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "trimmed.mp4"

    def original_audio_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "original_audio.wav"

    def vocals_stem_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "vocals.wav"

    def backing_stem_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "backing.wav"

    def custom_icon_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "custom_icon.png"

    def cached_ogv_path(self, project_id: str) -> Path:
        return self.cache_dir(project_id) / "dub_video.ogv"

    def cached_backing_path(self, project_id: str, fmt: str = "mp3") -> Path:
        ext = fmt if fmt in ("mp3", "wav", "ogg") else "mp3"
        return self.cache_dir(project_id) / f"_backing_track.{ext}"

    def cached_backing_ogg_path(self, project_id: str) -> Path:
        return self.cached_backing_path(project_id, "ogg")

    def cached_composite_backing_wav_path(self, project_id: str) -> Path:
        return self.cache_dir(project_id) / "composite_backing.wav"

    def create(self, project: Project | None = None) -> Project:
        proj = project or Project()
        proj_dir = self.project_dir(proj.id)
        proj_dir.mkdir(parents=True, exist_ok=True)
        self.save(proj)
        return proj

    def save(self, project: Project) -> Project:
        project.updated_at = utc_now_iso()
        proj_dir = self.project_dir(project.id)
        proj_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = proj_dir / "project.json.tmp"
        tmp_file.write_text(project.model_dump_json(indent=2), encoding="utf-8")
        tmp_file.replace(self.project_json_path(project.id))
        return project

    def load(self, project_id: str) -> Project:
        json_path = self.project_json_path(project_id)
        if not json_path.exists():
            raise ProjectNotFoundError(f"Project '{project_id}' not found.")
        raw = json.loads(json_path.read_text(encoding="utf-8"))
        return Project.model_validate(raw)

    def list_summaries(self) -> list[ProjectSummary]:
        summaries: list[ProjectSummary] = []
        if not self.root.exists():
            return summaries
        for child in self.root.iterdir():
            if not child.is_dir():
                continue
            json_path = child / "project.json"
            if not json_path.exists():
                continue
            try:
                proj = Project.model_validate(json.loads(json_path.read_text(encoding="utf-8")))
                summaries.append(
                    ProjectSummary(
                        id=proj.id,
                        name=proj.pack_info.name,
                        status=proj.status,
                        source_kind=proj.source.kind,
                        clip_count=len(proj.clips),
                        scene_duration=proj.scene_duration,
                        updated_at=proj.updated_at,
                    )
                )
            except Exception:
                continue
        summaries.sort(key=lambda item: item.updated_at, reverse=True)
        return summaries

    def delete(self, project_id: str) -> None:
        proj_dir = self.project_dir(project_id)
        if not proj_dir.exists():
            raise ProjectNotFoundError(f"Project '{project_id}' not found.")
        shutil.rmtree(proj_dir)
