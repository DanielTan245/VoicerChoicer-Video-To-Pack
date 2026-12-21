"""Unit tests for local ProjectStore JSON persistence."""

from __future__ import annotations

import pytest

from dubpack.exceptions import ProjectNotFoundError
from dubpack.models import PackInfo, Project
from dubpack.store import ProjectStore


def test_store_create_load_list_delete(project_store: ProjectStore) -> None:
    p1 = project_store.create(Project(pack_info=PackInfo(name="Scene One")))
    p2 = project_store.create(Project(pack_info=PackInfo(name="Scene Two")))

    loaded = project_store.load(p1.id)
    assert loaded.pack_info.name == "Scene One"

    summaries = project_store.list_summaries()
    assert len(summaries) == 2
    assert {s.id for s in summaries} == {p1.id, p2.id}

    project_store.delete(p1.id)
    with pytest.raises(ProjectNotFoundError):
        project_store.load(p1.id)
